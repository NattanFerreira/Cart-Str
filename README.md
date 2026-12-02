# 🛒 SmartCart STR — Carrinho de Supermercado Inteligente em Tempo Real

> **Projeto Final de Engenharia / Sistemas em Tempo Real**  
> **Disciplina:** PET2245 – Sistemas em Tempo Real  
> **Docente:** Prof. Dr. Petrucio Ricardo Tavares de Medeiros  
> **Autores / Desenvolvedores:**  
> - **Nattan Ferreira Lopes**  
> - **Anderson Esmael Da Silva**  

---

## 📋 Sumário
1. [Visão Geral do Projeto](#-1-visão-geral-do-projeto)
2. [Como o Projeto Funciona (Fluxo Ponta a Ponta)](#-2-como-o-projeto-funciona-fluxo-ponta-a-ponta)
3. [Fundamentação em Sistemas em Tempo Real (STR)](#-3-fundamentação-em-sistemas-em-tempo-real-str)
4. [Arquitetura do Sistema](#-4-arquitetura-do-sistema)
5. [Mecanismo de Histerese Temporal Anti-Flicker](#-5-mecanismo-de-histerese-temporal-anti-flicker)
6. [Catálogo de Produtos do MVP](#-6-catálogo-de-produtos-do-mvp)
7. [Estrutura de Arquivos](#-7-estrutura-de-arquivos)
8. [Guia de Instalação e Execução](#-8-guia-de-instalação-e-execução)
9. [Configuração do Firmware ESP32-CAM](#-9-configuração-do-firmware-esp32-cam)
10. [Bateria de Testes e Validação Automatizada](#-10-bateria-de-testes-e-validação-automatizada)
11. [Resultados Experimentais de Desempenho STR](#-11-resultados-experimentais-de-desempenho-str)

---

## 1. Visão Geral do Projeto

### Contextualização e Motivação
No varejo presencial contemporâneo (supermercados, atacadistas e lojas de conveniência), o gargalo mais crítico na experiência do consumidor reside no processo de **checkout**. As filas nos caixas tradicionais aumentam o tempo de permanência, sobrecarregam operadores humanos e geram fricção. Paralelamente, leitores manuais de código de barras estão sujeitos a erros operacionais de leitura ou esquecimento de itens.

### Solução Proposta: SmartCart STR
O **SmartCart STR** é um sistema distribuído ciberfísico de alta previsibilidade temporal que converte um carrinho de compras comum em uma estação inteligente autônoma. Através de um sensor de visão acoplado diretamente à borda superior do carrinho e direcionado para o interior do cesto, o sistema audita de forma ininterrupta o inventário de compras.

### Invariante Central: Presença Física no Cesto = Inventário Digital Atualizado
Ao contrário de soluções que exigem intervenção humana ativa (como pressionar botões de "Adicionar" ou "Retirar" ou escanear códigos de barra), o SmartCart STR atua de maneira 100% autônoma e contínua:
* **Entrada Automática:** No momento em que o consumidor deposita um item dentro do cesto, o produto é capturado pelo sensor de visão, identificado pelo modelo neural e registrado instantaneamente no subtotal da compra. O sistema emite **1 BEEP curto** de confirmação.
* **Retirada Automática:** Se o consumidor desiste e remove o item do carrinho, a ausência visual contínua do produto é detectada pela máquina de estados, que abate o produto do inventário e decrementa o valor total. O sistema emite **2 BEEPS** de confirmação de estorno.
* **Feedback Temporal Imediato:** O consumidor acompanha em tempo real cada item, quantidade, preço unitário, subtotal e métricas de telemetria através do Dashboard Web integrado.

---

## 2. Como o Projeto Funciona (Fluxo Ponta a Ponta)

O funcionamento completo do **SmartCart STR** ocorre em um ciclo contínuo de captura, transmissão, inferência, decisão e feedback:

1. **Captura na Borda (`ESP32-CAM` ou `clients/camera_pc_client.py`):**
   * A câmera (módulo físico ESP32-CAM com sensor OV2640, webcam do PC ou simulador de cesto virtual) captura quadros em resolução **QVGA (`320x240`)** compactados em **JPEG** (~24 KB por quadro) a uma taxa nominal de **20 FPS**.
   * Cada quadro é enviado como mensagem binária por uma conexão **WebSocket persistente** (`/ws/camera`) sobre TCP com a flag `TCP_NODELAY` ativada (evitando atrasos de agrupamento de pacotes).

2. **Ingestão sem Acúmulo de Fila (`src/server.py`):**
   * O servidor central assíncrono em Python (`asyncio`) recebe o quadro JPEG.
   * Na camada de ingestão, aplica-se descarte *drop-tail* com profundidade de buffer igual a 1 (`buffer depth = 1`): quadros antigos não processados são descartados para que o classificador analise **sempre o quadro mais recente** do cesto.

3. **Visão Computacional (`src/vision_pipeline.py`):**
   * O quadro JPEG é decodificado em memória e submetido ao modelo **YOLOv8n** (previamente aquecido na inicialização do servidor para evitar latência fria no primeiro ciclo).
   * Aplicam-se filtro de confiança (`CONFIDENCE_THRESHOLD = 0.40`) e Supressão de Não-Máximos (**NMS**, limiar `IoU = 0.40`) para evitar contagens duplicadas de um mesmo objeto.
   * As classes detectadas do conjunto COCO (`bottle`, `cup`, `wine glass`, `cell phone`) são mapeadas para os produtos do catálogo definido em `src/config.py`.

4. **Máquina de Estados e Histerese (`src/cart_manager.py`):**
   * O gerenciador compara os produtos detectados no quadro atual com o inventário ativo do carrinho.
   * Um novo item só é confirmado após aparecer por **2 quadros consecutivos** (`PRESENCE_CONFIRM_FRAMES = 2`), bloqueando ruídos pontuais.
   * Um item já presente só é removido se desaparecer continuamente por mais de **1,2 segundo** (`ABSENCE_TIMEOUT_SEC = 1.2`), tornando o sistema imune a oclusões rápidas causadas pela mão do consumidor.

5. **Telemetria Monotônica e Resposta (`src/telemetry_str.py` & `static/`):**
   * Todo o ciclo é cronometrado com relógio monotônico de alta resolução (`time.perf_counter_ns`).
   * O servidor envia um `ACK_FRAME` de volta à câmera (incluindo comandos de beep para o buzzer no GPIO 13) e transmite o estado atualizado via WebSocket (`/ws/dashboard`) para o **Dashboard Web**.
   * No navegador, o consumidor visualiza o vídeo anotado com *bounding boxes*, a lista atualizada de compras, o gráfico de latência em tempo real frente ao deadline ($D = 3000\text{ ms}$) e ouve os alertas sonoros via Web Audio API.

---

## 3. Fundamentação em Sistemas em Tempo Real (STR)

### 3.1. Classificação de Criticidade Temporal
* **Soft Real-Time (na Interação com o Consumidor):** O sistema deve fornecer feedback auditivo e visual dentro do prazo operacional ($D = 3000\text{ ms}$). A eventual perda esporádica de um prazo não acarreta falha catastrófica nem risco à vida, mas degradaria a fluidez perceptiva e a confiança do usuário.
* **Firm Real-Time (na Camada de Ingestão de Quadros de Vídeo):** No pipeline de processamento de imagem, a utilidade de um quadro de vídeo vencido cai imediatamente a zero. O sistema adota a política de descarte *drop-tail* (buffer depth = 1), assegurando que o classificador neural processe sempre o frame mais recente (`CAMERA_GRAB_LATEST`), prevenindo saturação de fila (*bufferbloat*) e acúmulo de atraso em cascata.

### 3.2. Decomposição do Pior Tempo de Execução (WCET)
A latência de ponta a ponta ($T_{\text{total}}$) de cada ciclo do sistema é modelada pela soma do tempo de execução de suas tarefas constituintes:

$$T_{\text{WCET}} = T_{\text{captura}} + T_{\text{envio}} + T_{\text{inferência}} + T_{\text{registro}} + T_{\text{retorno}} \le D$$

| Componente da Tarefa | Notação | Descrição |
| :--- | :---: | :--- |
| **Aquisição do Frame** | $\tau_1$ ($T_{\text{captura}}$) | Amostragem no sensor OV2640 (ou webcam/virtual) e codificação JPEG |
| **Transmissão de Rede** | $\tau_2$ ($T_{\text{envio}}$) | Segmentação TCP/WebSocket com flag `TCP_NODELAY` ativada |
| **Inferência Neural** | $\tau_3$ ($T_{\text{inferência}}$) | Decodificação de imagem, feedforward YOLOv8n e Non-Maximum Suppression |
| **Máquina de Estados** | $\tau_4$ ($T_{\text{registro}}$) | Verificação de histerese temporal e atualização do inventário |
| **Retorno / Telemetria** | $\tau_5$ ($T_{\text{retorno}}$) | Transmissão de broadcast para o Dashboard e comando do buzzer (`ACK_FRAME`) |

### 3.3. Admissibilidade Temporal e Slack Time
* **Prazo Limite Global (Deadline $D$):** $3000\text{ ms}$ (3 segundos).
* **Limiar Ergonômico de Interação Humana ($D_{\text{HCI}}$):** $500\text{ ms}$ (meio segundo).
* **Folga Temporal (Slack Time):** $\text{Slack Time} = D - \text{WCET}$. Nos ensaios em ambiente local (`Localhost`), o WCET medido foi de $481{,}55\text{ ms}$ (média de $82{,}44\text{ ms}$), garantindo $0\%$ de violações tanto no limite ergonômico quanto no deadline global ($2518{,}45\text{ ms}$ de folga).

---

## 4. Arquitetura do Sistema

O sistema adota uma arquitetura distribuída cliente-servidor orientada a eventos assíncronos e streaming contínuo sobre WebSockets:

```mermaid
flowchart TD
    subgraph Borda["Borda Física (Nó Embarcado - ESP32-CAM / PC Client)"]
        A["Sensor OV2640 / Borda do Cesto"] -->|Captura QVGA / JPEG| B["Buffer Duplo em PSRAM"]
        B -->|Drenagem CAMERA_GRAB_LATEST| C["Cliente WebSocket TCP_NODELAY"]
        C -->|1 Beep Adição / 2 Beeps Remoção| H["Buzzer Piezoelétrico GPIO 13"]
    end

    subgraph Rede["Canal de Transporte"]
        C -->|Frames Binários JPEG ~24KB| D["Canal WebSocket /ws/camera"]
        D -->|ACK_FRAME e Comandos Sonoros| C
    end

    subgraph Servidor["Servidor Central STR (Python Backend)"]
        D --> E["Recepção Assíncrona - server.py"]
        E --> F["Pipeline Visão YOLOv8n / NMS"]
        F --> G["Gerenciador de Cesto com Histerese"]
        G --> I["Módulo Telemetria STR Monotônica"]
        I --> J["Broadcaster WebSocket /ws/dashboard"]
    end

    subgraph Dashboard["Interface Homem-Máquina (Frontend)"]
        J --> K["Dashboard Web / Canvas STR"]
        K -->|Exibição em Tempo Real| L["Stream de Vídeo, HUD, Tabela de Carrinho e Gráfico de Latência"]
    end
```

### Componentes Principais:
1. **Nó de Borda (`ESP32-CAM AI-Thinker` ou Clientes Python):**
   * Microcontrolador ESP32 Dual-Core @ 240MHz com 4MB de PSRAM externa e sensor OV2640 em resolução QVGA ($320 \times 240$).
   * Buzzer piezoelétrico conectado ao GPIO 13 com sinalização sonora diferenciada (1 beep para adição, 2 beeps para retirada).
   * Clientes Python para execução sem hardware dedicado: `clients/camera_pc_client.py` (local) e `clients/camera_pc_client_nuvem.py` (com controle de fluxo via `ACK_FRAME` para nuvem).
2. **Canal de Comunicação (WebSocket sobre TCP):**
   * Transmissão ponto a ponto em conformidade com a RFC 6455.
   * Flag de socket `TCP_NODELAY` ativada, desativando o algoritmo de Nagle para despacho instantâneo dos frames sem agrupamento de pacotes, preservando a integridade dos bytes JPEG.
3. **Servidor Central de Inferência e Lógica (`src/server.py`):**
   * Loop de eventos assíncrono em `asyncio` e servidor HTTP/WS unificado na porta `8765` (configurável via variável de ambiente `PORT`).
   * Modelo de visão computacional **YOLOv8n** com aquecimento prévio (*warm-up*) e algoritmo de supressão de não-máximos (NMS) com limiar IoU = 0.40.
4. **Instrumentação e Telemetria de Tempo Real (`src/telemetry_str.py`):**
   * Relógio monotônico de alta resolução (`time.perf_counter_ns`).
   * Medições ao vivo de latência média, desvio padrão, pior caso (WCET), jitter instantâneo, jitter médio, slack time e contagem de violações.
5. **Dashboard Web Interativo (`static/`):**
   * Interface responsiva com tema escuro (*Dark Glassmorphism*).
   * Gráfico dinâmico em HTML5 Canvas comparando a latência de cada frame contra a linha vermelha do deadline ($D = 3000\text{ ms}$).
   * Web Audio API para reprodução dos beeps sincronizados diretamente no navegador.

---

## 5. Mecanismo de Histerese Temporal Anti-Flicker

Em sistemas de visão contínua aplicados a cestos de compras, oscilações rápidas de iluminação ou a passagem passageira da mão do cliente sobre um produto poderiam gerar oclusões momentâneas (falsas retiradas seguidas de falsas adições).

Para garantir **estabilidade determinística**, o módulo `cart_manager.py` implementa dois limiares temporais de histerese:

```
[Produto Detectado pela 1ª vez] 
             │
             ▼
   Frame 1: Pendente (Histerese de Entrada)
             │
             ▼ (Detectado novamente no próximo frame ~100ms)
   Frame 2: CONFIRMADO NO CARRINHO (Emite 1 BEEP)
             │
   ============================== [ PRODUTO NO CESTO ]
             │
   (Mão do usuário oclui o item ou ruído pontual de 1-2 quadros)
             │
             ▼
   Ausência transitória (< 1.2s): ITEM MANTIDO NO CARRINHO (Sem oscilação)
             │
             ▼ (Ausência contínua ultrapassa ABSENCE_TIMEOUT_SEC = 1.2s)
   CONFIRMADA A RETIRADA DO PRODUTO (Subtotal decrementado, Emite 2 BEEPS)
```

1. **Janela de Confirmação de Entrada (`PRESENCE_CONFIRM_FRAMES = 2`):**
   Exige que o produto seja detectado por pelo menos 2 quadros consecutivos antes de ser contabilizado, descartando reflexos ou falsos positivos breves.
2. **Tolerância de Ausência Contínua (`ABSENCE_TIMEOUT_SEC = 1.2 s`):**
   Se o produto sumir do campo de visão por intervalos menores que 1,2 segundo, ele permanece intacto no carrinho, absorvendo oclusões normais de manuseio.

---

## 6. Catálogo de Produtos do MVP

O sistema utiliza classes nativas pré-treinadas da arquitetura YOLOv8n (Dataset COCO), dispensando treinamento adicional e garantindo alta capacidade de generalização:

| Código | Produto | Classe COCO (ID) | Preço Unitário | Sinalização Sonora |
| :---: | :--- | :---: | :---: | :---: |
| `PROD-001` | **Garrafa de Água Mineral 500ml** | `bottle` (ID 39) | R$ 3,50 | 1 Beep na entrada / 2 Beeps na saída |
| `PROD-002` | **Copo / Caneca de Vidro** | `cup` / `wine glass` (IDs 41, 40) | R$ 15,00 | 1 Beep na entrada / 2 Beeps na saída |
| `PROD-003` | **Smartphone Galaxy / iPhone** | `cell phone` (ID 67) | R$ 1.250,00 | 1 Beep na entrada / 2 Beeps na saída |

---

## 7. Estrutura de Arquivos

```plaintext
CartSTR/
├── README.md                     # Documentação principal do projeto
├── requirements.txt              # Dependências Python do servidor
├── build.sh                      # Script de build para deploy em nuvem (PyTorch CPU + headless)
├── render.yaml                   # Configuração de deploy no Render
├── src/                          # Núcleo do servidor e lógica STR
│   ├── __init__.py
│   ├── config.py                 # Parâmetros de STR, rede, histerese e catálogo de produtos
│   ├── cart_manager.py           # Máquina de estados do cesto com histerese temporal e inventário
│   ├── vision_pipeline.py        # Pipeline de Visão Computacional com YOLOv8n e NMS
│   ├── telemetry_str.py          # Instrumentação de tempo real de alta precisão (ns)
│   └── server.py                 # Servidor Central HTTP e WebSocket (/ws/camera e /ws/dashboard)
├── clients/                      # Clientes de câmera (PC / Simulador Virtual)
│   ├── camera_pc_client.py       # Cliente/simulador local via Webcam ou Cesto Virtual
│   └── camera_pc_client_nuvem.py # Cliente otimizado para nuvem (controle de fluxo via ACK_FRAME)
├── tests/                        # Suíte de testes e benchmark STR
│   ├── test_add_remove_flow.py   # Teste unitário da histerese de entrada, permanência e saída
│   ├── test_system.py            # Teste automatizado de integração ponta a ponta
│   └── benchmark_str.py          # Instrumentador estatístico de latência, jitter, WCET e rede
├── models/                       # Pesos neurais do modelo de visão computacional
│   └── yolov8n.pt                # Pesos pré-treinados do modelo YOLOv8n
├── docs/                         # Documentação acadêmica, relatórios e gráficos
│   ├── avaliacao.txt             # Relatório técnico formal de respostas da disciplina STR
│   ├── COMPARATIVO_LOCAL_VS_NUVEM.md  # Relatório comparativo Localhost vs. Nuvem (Render)
│   ├── COMPARATIVO_LOCAL_VS_NUVEM.pdf # Versão PDF do relatório comparativo
│   ├── graficos_str/             # Gráficos dos ensaios experimentais (latência, decomposição, jitter/FPS)
│   └── resultados/               # Dados brutos em JSON coletados pelo benchmark
├── apresentacao/                 # Pasta reservada para os slides da apresentação do projeto
├── static/                       # Frontend do Dashboard Web
│   ├── index.html                # Estrutura visual, identificação acadêmica, vídeo e HUD
│   ├── app.js                    # Lógica WebSocket, gráfico de latência e áudio Web Audio API
│   └── style.css                 # Tema escuro moderno com glassmorphism
└── firmware_esp32_cam/           # Código-fonte e documentação para o microcontrolador
    ├── README_ESP32.md           # Guia de ligação e gravação do nó embarcado
    └── carrinho_esp32_cam/
        └── carrinho_esp32_cam.ino # Firmware C++ para Arduino IDE (AI-Thinker ESP32-CAM)
```

---

## 8. Guia de Instalação e Execução

### 8.1. Pré-requisitos
* Sistema Operacional: Linux (Fedora, Ubuntu, Debian), macOS ou Windows.
* Python: versão 3.10 ou superior.
* Arduino IDE (caso vá gravar o firmware no módulo físico ESP32-CAM).

### 8.2. Configuração do Ambiente Python
Recomenda-se a criação de um ambiente virtual para o isolamento dos pacotes:

```bash
# 1. Navegue até o diretório raiz do projeto
cd /caminho/para/CartSTR

# 2. Crie e ative o ambiente virtual
python3 -m venv venv
source venv/bin/activate

# 3. Instale as dependências requeridas
pip install -r requirements.txt
```
*(Em máquinas locais onde deseje visualizar a janela de preview do `camera_pc_client.py` com GUI, utilize `opencv-python` caso `opencv-python-headless` não exiba janelas).*

---

### 8.3. Passo 1: Iniciar o Servidor Central STR
Em um terminal dedicado, execute a partir da raiz do projeto:
```bash
python3 -m src.server
```
O servidor inicializará exibindo o banner formal da disciplina:
```text
======================================================================
  SMARTCART STR - SISTEMA DE CARRINHO INTELIGENTE EM TEMPO REAL
  Disciplina: PET2245 - Sistemas em Tempo Real
  Docente: Prof. Dr. Petrucio Ricardo Tavares de Medeiros
  Autores: Nattan Ferreira Lopes e Anderson Esmael Da Silva
======================================================================
  Monitoramento Automático de Cesto por Visão Computacional de Borda
[STR] Servidor Unificado rodando em http://0.0.0.0:8765
[STR] Endpoint Câmera ESP32-CAM: ws://0.0.0.0:8765/ws/camera
[STR] Endpoint Dashboard Web:    ws://0.0.0.0:8765/ws/dashboard
[STR] Requisito Deadline:        D = 3000.0 ms
======================================================================
```

---

### 8.4. Passo 2: Acessar o Dashboard Web
Abra o navegador de sua preferência no endereço:
```
http://localhost:8765
```
Você verá o Dashboard com as informações formais da disciplina, os cards de telemetria STR, o monitor de vídeo e a tabela do carrinho.

---

### 8.5. Passo 3: Conectar a Fonte de Vídeo

Você pode alimentar o sistema com o **nó físico ESP32-CAM** ou com os **clientes/simuladores de PC**:

#### Opção A: Executar com o Emulador / Câmera de PC (Local)
Em um segundo terminal, execute:
```bash
python3 clients/camera_pc_client.py
```
*(Para forçar a geração de imagens virtuais sem acessar webcam, adicione `--virtual`)*.

Controles interativos no modo virtual:
* `[1]`: Coloca / Retira a **Garrafa de Água** no cesto.
* `[2]`: Coloca / Retira o **Copo de Vidro** no cesto.
* `[3]`: Coloca **ambos** os produtos no cesto simultaneamente.
* `[0]`: Esvazia completamente o cesto.
* `[Q]`: Encerra o emulador.

#### Opção B: Executar com o Cliente Otimizado para Nuvem
Para conectar a webcam ou o cesto virtual ao servidor hospedado remotamente (aplicando controle de fluxo via `ACK_FRAME` para evitar *bufferbloat*):
```bash
python3 clients/camera_pc_client_nuvem.py --virtual
```

#### Opção C: Executar com o ESP32-CAM Físico
Siga as instruções da seção seguinte (ou de [`firmware_esp32_cam/README_ESP32.md`](firmware_esp32_cam/README_ESP32.md)) para compilar e gravar a placa.

---

## 9. Configuração do Firmware ESP32-CAM

Para utilizar a placa microcontrolada acoplada ao carrinho físico:

1. Abra o arquivo `firmware_esp32_cam/carrinho_esp32_cam/carrinho_esp32_cam.ino` na **Arduino IDE**.
2. Defina os parâmetros da sua rede local:
   ```cpp
   // Preencha com os dados do seu roteador Wi-Fi:
   const char* WIFI_SSID     = "SUA_REDE_WIFI";
   const char* WIFI_PASSWORD = "SUA_SENHA_WIFI";

   // Endereço IP do computador onde o server.py está rodando:
   const char* WS_SERVER_HOST = "192.168.1.100"; // Obtenha via `hostname -I` no terminal
   const int   WS_SERVER_PORT = 8765;
   const char* WS_SERVER_PATH = "/ws/camera";
   ```
3. Na Arduino IDE, configure os parâmetros em **Ferramentas**:
   * **Placa:** `AI Thinker ESP32-CAM`
   * **PSRAM:** `Enabled` (indispensável para os buffers de imagem)
   * **CPU Frequency:** `240MHz (WiFi/BT)`
   * **Upload Speed:** `115200` ou `921600`
4. Conecte o pino `GPIO 0` ao `GND` para entrar no modo bootloader, faça o upload e, ao finalizar, remova a ponte e pressione o botão **RST**.

---

## 10. Bateria de Testes e Validação Automatizada

O projeto conta com uma suíte de testes automatizados para comprovar a conformidade funcional e temporal:

### 1. Teste de Histerese Temporal e Fluxo do Cesto
Valida os estados transitórios, a janela anti-ruído na entrada, a imunidade contra oclusões momentâneas da mão do consumidor e o estorno automático na saída:
```bash
python3 tests/test_add_remove_flow.py
```

### 2. Benchmark de Desempenho STR (Latência, Jitter e WCET)
Com o servidor em execução (local ou remoto), execute em outro terminal:
```bash
python3 tests/benchmark_str.py
```
O benchmark executa fase de aquecimento (*warm-up*) e transmite uma rajada periódica de quadros pela esteira WebSocket, gerando a análise estatística de latência ponta a ponta, decomposição servidor vs. rede, jitter e WCET frente aos prazos de 3000 ms e 500 ms.

### 3. Teste de Integração Ponta a Ponta
Simula a comunicação completa entre Câmera, Servidor e Dashboard Web:
```bash
python3 tests/test_system.py
```

---

## 11. Resultados Experimentais de Desempenho STR

Os ensaios empíricos comparativos foram coletados com `tests/benchmark_str.py` (200 ciclos consecutivos a 20 FPS nominais, quadros QVGA de 24,07 KB) em dois ambientes executando exatamente o mesmo código de servidor: **Localhost** (`ws://127.0.0.1:8765`) e **Nuvem Pública no Render** (`wss://smartcart-str.onrender.com`). A análise detalhada e os gráficos encontram-se em [`docs/COMPARATIVO_LOCAL_VS_NUVEM.md`](docs/COMPARATIVO_LOCAL_VS_NUVEM.md).

| Métrica Avaliada | Localhost (PC Local) | Nuvem (Render) | Status / Impacto |
| :--- | :---: | :---: | :--- |
| **Latência Média Ponta a Ponta** | **82,44 ms** | **550,18 ms** | 6,67× menor no processamento local |
| **Mediana (P50)** | 73,97 ms | 516,05 ms | Metade dos ciclos locais < 74 ms |
| **Pior Caso Medido (WCET)** | **481,55 ms** | **2905,58 ms** | Local mantém margem > 2,5 s para 3000 ms |
| **Jitter Médio** | **19,65 ms** | **86,83 ms** | Estabilidade temporal 4,42× superior localmente |
| **Transporte de Rede / Internet** | **2,37 ms (2,9%)** | **393,59 ms (71,5%)** | Gargalo de rede pública domina na nuvem |
| **Vazão Efetiva Sustentada (FPS)** | **12,13 FPS** | **1,82 FPS** | Resposta fluida apenas em Edge / Local |
| **Violações Deadline Global (3000 ms)** | **0 / 200 (0,00%)** | **0 / 200 (0,00%)** | ✅ Ambos cumprem o deadline operacional |
| **Violações Limiar Humano (500 ms)** | **0 / 200 (0,00%)** | **155 / 200 (77,50%)** | ✅ Localhost atende integralmente ao limiar HCI |

Os resultados comprovam que a arquitetura do **SmartCart STR** atende com rigor às exigências de sistemas em tempo real quando executada em **borda ou servidor local (Edge / LAN)**, mantendo **0% de violações** tanto no deadline global ($3000\text{ ms}$) quanto no limiar de conforto humano ($500\text{ ms}$).

---

> *Projeto desenvolvido e submetido para avaliação na disciplina PET2245 – Sistemas em Tempo Real (Prof. Dr. Petrucio Ricardo Tavares de Medeiros).*
