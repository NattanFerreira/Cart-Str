# 📊 Relatório Experimental Comparativo de Sistemas em Tempo Real (STR): Execução Local (Edge/LAN) vs. Nuvem Pública (Render)

> **Projeto:** SmartCart STR — Carrinho de Supermercado Inteligente em Tempo Real  
> **Disciplina:** PET2245 – Sistemas em Tempo Real  
> **Docente:** Prof. Dr. Petrucio Ricardo Tavares de Medeiros  
> **Autores:** Nattan Ferreira Lopes e Anderson Esmael Da Silva  
> **Data do Experimento:** 30/11/2026  
> **Endpoints Avaliados:** `ws://localhost:8765` (Localhost) vs. `wss://smartcart-str.onrender.com` (Render Cloud)

---

## 1. Objetivo e Metodologia Experimental

Este documento apresenta a avaliação empírica e comparativa de desempenho temporal do servidor WebSocket de visão computacional do **SmartCart STR** operando em dois paradigmas arquiteturais distintos:

1. **Processamento Local / Borda (Edge / Localhost):** Servidor executando localmente na mesma máquina/rede do cliente emulador do cesto (`ws://localhost:8765`), eliminando saltos de roteamento externo (WAN) e sobrecarga de criptografia de transporte.
2. **Processamento em Nuvem Pública (Cloud / Render PaaS):** Servidor implantado remotamente no provedor **Render** (`wss://smartcart-str.onrender.com`), sujeito a compartilhamento multitenant de vCPU, proxy reverso HTTP/TLS 1.3 e travessia de enlaces de Internet pública.

### 1.1. Parâmetros Controlados de Bancada (Invariantes do Ensaio)
Para assegurar rigor científico e comparabilidade estrita entre os dois cenários, ambos os testes foram conduzidos pelo mesmo instrumentador monotônico (`benchmark_str.py`, baseado em `time.perf_counter_ns` com resolução de nanossegundos) sob condições idênticas de carga:

| Parâmetro de Controle | Especificação Utilizada |
| :--- | :--- |
| **Tamanho Amostral ($N$)** | **500 ciclos periódicos** contínuos por ambiente (+ 5 ciclos prévios de *warm-up* descartados após reset de acumuladores) |
| **Taxa de Amostragem Nominal** | $f_s = 20{,}0\text{ FPS}$ (Período nominal $T = 50{,}00\text{ ms}$) |
| **Resolução e Codificação de Vídeo** | QVGA ($320 \times 240$ pixels), JPEG qualidade 85 com textura determinística de sensor CMOS |
| **Payload do Pacote de Vídeo (Ida)** | **24.643 bytes (24,07 KB)** por quadro ($\approx 17$ segmentos MTU Ethernet/TCP de 1.500 B) |
| **Payload do Pacote ACK (Retorno)** | **66 a 67 bytes** em JSON (`{"evento": "ACK_FRAME", "seq": i, "proc_ms": ..., "dets": ...}`) |
| **Pipeline Neural no Servidor** | **YOLOv8n** (`yolov8n.pt`, `imgsz=320`, `conf=0.40`, NMS `IoU=0.40`) + Máquina de Histerese + Re-encode JPEG |
| **Otimização de Transporte TCP** | WebSocket RFC 6455 com flag `TCP_NODELAY` ativa (Algoritmo de Nagle desativado) |

### 1.2. Caracterização de Hardware e Infraestrutura

| Característica | Ambiente 1: Localhost (Edge Host) | Ambiente 2: Nuvem (Render Free Tier) |
| :--- | :--- | :--- |
| **Processador (CPU)** | AMD Ryzen 5 3500U (4 Cores / 8 Threads @ até 3,70 GHz) | vCPU Compartilhada Cloud (`0,1 CPU` cgroup throttled, `TORCH_NUM_THREADS=1`) |
| **Memória RAM** | 9,6 GiB DDR4 (Sistema Operacional GPOS Fedora Linux 45) | 512 MB RAM isolada em container Linux (`MALLOC_ARENA_MAX=2`, RSS $\approx 422\text{ MB}$) |
| **Canal de Rede** | Interface Loopback (`127.0.0.1`), WebSocket puro (`ws://`) | Rede WAN de Internet pública (região do Render não verificada) + Proxy Reverso TLS 1.3 (`wss://`) |
| **Runtime Python** | Python 3.15.2 + PyTorch 2.15.0+cpu | Python 3.11.11 + PyTorch CPU |

---

## 2. Modelagem Temporal e Equações de Medição

A latência de ponta a ponta ($L_{\text{E2E}, i}$) do $i$-ésimo ciclo compreende o intervalo monotônico desde o despacho do quadro binário JPEG no cliente até a recepção da confirmação `ACK_FRAME` após a inferência e atualização do carrinho:

$$L_{\text{E2E}, i} = t_{\text{chegada\_ack}, i} - t_{\text{envio\_frame}, i} = C_{\text{servidor}, i} + T_{\text{rede}, i}$$

Onde:
* **$C_{\text{servidor}, i}$ (`proc_ms`):** Tempo interno medido no servidor compreendendo decodificação JPEG ($\tau_{\text{decode}}$), inferência neural YOLOv8n + NMS ($\tau_{\text{inferência}}$), máquina de estados com histerese temporal ($\tau_{\text{registro}}$) e codificação para o Dashboard ($\tau_{\text{encode}}$).
* **$T_{\text{rede}, i} = L_{\text{E2E}, i} - C_{\text{servidor}, i}$:** Sobrecarga combinada de transmissão de subida do frame de 24,07 KB, criptografia/descriptografia TLS, travessia de roteadores/proxy e retorno do ACK de 67 B.
* **Jitter Instantâneo ($J_i$):** Variação absoluta da latência entre ciclos consecutivos ($N - 1 = 499$ transições):
  $$J_i = \left| L_{\text{E2E}, i} - L_{\text{E2E}, i-1} \right|$$
* **Folga Temporal (Slack Time) e Fator de Utilização ($U$):**
  $$\text{Slack}_{\text{WCET}} = D - \text{WCET}, \qquad U_{\text{WCET}} = \frac{\text{WCET}}{D} \times 100\%$$

---

## 3. Tabela Comparativa Global das Medidas STR ($N = 500$ Ciclos)

Os dados brutos integrais encontram-se arquivados em `resultados_str_local.json` e `resultados_str_render.json`. A tabela abaixo consolida todas as grandezas estatísticas obtidas:

| Grandeza / Métrica de Tempo Real | Localhost (`ws://`) | Render Cloud (`wss://`) | Razão / Diferença (Render vs. Local) |
| :--- | :---: | :---: | :---: |
| **Tempo de Handshake Inicial (WS / TLS)** | `58,83 ms` | `990,97 ms` | **`16,85×` maior** (`+932,14 ms`) |
| **Latência do 1º Quadro (Cold/Warm-up)** | `85,71 ms` | `811,21 ms` | **`9,46×` maior** (`+725,50 ms`) |
| **Vazão Efetiva Sustentada (FPS Real)** | **`12,69 FPS`** | **`1,86 FPS`** | **Queda de `85,34%`** na taxa de quadros |
| **Duração Total para 500 Quadros** | `39,39 s` | `268,38 s` | `6,81×` mais demorado |
| **Latência E2E Média ($\mu_L$)** | **`78,77 ms`** | **`536,73 ms`** | **`6,81×` maior** (`+457,96 ms`) |
| **Latência E2E Mediana (P50)** | `70,08 ms` | `513,15 ms` | **`7,32×` maior** (`+443,07 ms`) |
| **Desvio Padrão da Latência ($\sigma_L$)** | `35,69 ms` | `58,40 ms` | `+63,64%` (`+22,71 ms`) |
| **Latência E2E Mínima (Melhor Caso / BCET)** | `54,33 ms` | `402,75 ms` | **`7,41×` maior** (`+348,42 ms`) |
| **Latência E2E Percentil P95** | `118,01 ms` | `618,63 ms` | **`5,24×` maior** (`+500,61 ms`) |
| **Latência E2E Percentil P99** | `252,48 ms` | `715,94 ms` | **`2,84×` maior** (`+463,46 ms`) |
| **Pior Caso Ponta a Ponta ($\text{WCET}_{\text{E2E}}$)** | **`445,26 ms`** | **`858,07 ms`** | **`1,93×` maior** (`+412,81 ms`) |
| **Jitter E2E Médio ($\mu_J$)** | **`16,06 ms`** | **`53,92 ms`** | **`3,36×` maior** (`+37,87 ms`) |
| **Jitter E2E Mediano (P50)** | `6,13 ms` | `41,12 ms` | **`6,71×` maior** (`+34,99 ms`) |
| **Desvio Padrão do Jitter ($\sigma_J$)** | `37,48 ms` | `51,74 ms` | `+38,04%` (`+14,26 ms`) |
| **Jitter E2E Mínimo** | `0,0488 ms` | `0,0251 ms` | Ordem de dezenas de $\mu\text{s}$ em ambos |
| **Jitter E2E Percentil P95** | `57,77 ms` | `139,58 ms` | **`2,42×` maior** (`+81,82 ms`) |
| **Pior Caso de Jitter E2E ($J_{\max}$)** | `350,05 ms` | `455,31 ms` | **`1,30×` maior** (`+105,27 ms`) |

---

## 4. Decomposição de Gargalos: Computação (CPU/YOLO) vs. Rede (TCP/TLS/WAN)

A instrumentação dupla implementada no protocolo (`proc_ms` no servidor vs. RTT no cliente) permite isolar exatamente onde o tempo é consumido em cada arquitetura:

| Subsistema da Esteira STR | Localhost (`ws://`) | Render Cloud (`wss://`) | Impacto Relativo |
| :--- | :---: | :---: | :--- |
| **Processamento Servidor — Média ($C_{\text{servidor}}$)** | `76,30 ms` (`96,86%` do E2E) | `168,42 ms` (`31,38%` do E2E) | **`2,21×` mais lento** na vCPU compartilhada |
| **Processamento Servidor — Mediana (P50)** | `67,68 ms` | `169,86 ms` | **`2,51×` mais lento** |
| **Processamento Servidor — WCET** | `441,71 ms` | `292,39 ms` | Spike pontual de GPOS local vs. throttling constante em nuvem |
| **Jitter Interno do Servidor — Médio** | `15,98 ms` (P50: `6,16 ms`) | `26,07 ms` (P50: `17,28 ms`) | `+63,17%` de variação interna na nuvem |
| **Transporte de Rede — Média ($T_{\text{rede}}$)** | **`2,47 ms`** (`3,14%` do E2E) | **`368,32 ms`** (`68,62%` do E2E) | **`148,85×` maior** na nuvem pública |
| **Transporte de Rede — Desvio Padrão** | `0,30 ms` | `48,26 ms` | **`160,69×` mais instável** (jitter de WAN) |
| **Transporte de Rede — Pior Caso** | `3,88 ms` | `688,28 ms` | **`177,43×` maior** |

### Visualização Gráfica dos Dados Coletados

![Série Temporal de Latência Ponta a Ponta](docs/graficos_str/serie_latencia_e2e.png)

![Decomposição de Tarefas e Percentis](docs/graficos_str/decomposicao_tarefas_str.png)

![Distribuição Estatística de Latência e Jitter](docs/graficos_str/distribuicao_jitter_boxplot.png)

---

## 5. Análise de Admissibilidade Temporal e Cumprimento de Deadlines

Na literatura e na especificação do projeto SmartCart STR (`avaliacao.txt` e `config.py`), avaliam-se três níveis de prazos (deadlines):
1. **$D_{\text{HCI\_imediato}} = 300{,}0\text{ ms}$:** Limiar cognitivo clássico (Miller, 1968; Card et al., 1983) no qual o consumidor sente a resposta sonora/visual como **imediata** ao soltar o item no cesto.
2. **$D_{\text{HCI\_tolerável}} = 500{,}0\text{ ms}$:** Limite superior tolerável antes que o usuário perceba hesitação do sistema (risco de retirar e reapresentar o produto).
3. **$D_{\text{sistema}} = 3000{,}0\text{ ms}$:** Deadline operacional relaxado definido no servidor (`config.py`) para supervisão global Soft Real-Time do dashboard.

| Referencial de Deadline ($D$) | Indicador STR | Localhost (Edge) | Render (Cloud) | Veredito Comparativo |
| :--- | :--- | :---: | :---: | :--- |
| **$D = 300\text{ ms}$**<br>*(Resposta Imediata HCI)* | $\text{Slack}_{\text{médio}}$ / $\text{Slack}_{\text{WCET}}$<br>Utilização $U_{\text{média}}$ / $U_{\text{WCET}}$<br>Violações de Prazo | `+221,23 ms` / `-145,26 ms`<br>`26,26%` / `148,42%`<br>**`3 / 500 (0,60%)`** | `-236,73 ms` / `-558,07 ms`<br>`178,91%` / `286,02%`<br>**`500 / 500 (100,00%)`** | **Local:** 99,4% imediato (Soft RT).<br>**Render:** 100% de violação ($\text{BCET} = 402{,}8\text{ ms}$). |
| **$D = 500\text{ ms}$**<br>*(Tolerância Máxima HCI)* | $\text{Slack}_{\text{médio}}$ / $\text{Slack}_{\text{WCET}}$<br>Utilização $U_{\text{média}}$ / $U_{\text{WCET}}$<br>Violações de Prazo | `+421,23 ms` / **`+54,74 ms`**<br>`15,75%` / `89,05%`<br>**`0 / 500 (0,00%)` ✅** | `-36,73 ms` / `-358,07 ms`<br>`107,35%` / `171,61%`<br>**`392 / 500 (78,40%)` ❌** | **Local:** Zero violações.<br>**Render:** Violado em 78,4% dos quadros. |
| **$D = 3000\text{ ms}$**<br>*(Deadline Global Sistema)* | $\text{Slack}_{\text{médio}}$ / $\text{Slack}_{\text{WCET}}$<br>Utilização $U_{\text{média}}$ / $U_{\text{WCET}}$<br>Violações de Prazo | `+2921,23 ms` / **`+2554,74 ms`**<br>`2,63%` / `14,84%`<br>**`0 / 500 (0,00%)` ✅** | `+2463,27 ms` / **`+2141,93 ms`**<br>`17,89%` / `28,60%`<br>**`0 / 500 (0,00%)` ✅** | Ambos atendem com folga superior a `2,1 s` (`0%` de falhas). |

---

## 6. Discussão Técnica sob a Ótica de Sistemas em Tempo Real (PET2245)

### 6.1. Inversão do Gargalo Dominante (CPU Bound → Network Bound)
* **Em Localhost (`ws://localhost:8765`):** O sistema é puramente limitado por computação (**CPU-bound**). O transporte via loopback consome apenas **2,47 ms (`3,14%`)** com desvio padrão desprezível de **0,30 ms**, enquanto **96,86% (`76,30 ms`)** da latência provém da inferência convolucional do YOLOv8n em CPU.
* **No Render (`wss://smartcart-str.onrender.com`):** Ocorre uma inversão arquitetural completa — o sistema torna-se dominado pela rede (**Network-bound**). O transporte WAN + TLS 1.3 + proxy reverso salta para **368,32 ms (`68,62%` da latência total)**, adicionando sozinho mais de 365 ms de atraso fixo e 48,26 ms de desvio padrão por flutuações de enfileiramento em roteadores intermediários.

### 6.2. Escalonamento de CPU: GPOS Local vs. Container Cgroup Cloud
Um fenômeno clássico de Sistemas em Tempo Real emerge ao comparar a mediana (P50) e o pior caso (WCET) internos do servidor (`proc_ms`):
* Na **mediana (P50)** e no **P95**, o processador local Ryzen 5 3500U (`67,68 ms` / `115,72 ms`) é **2,5× mais rápido** que a vCPU compartilhada do Render (`169,86 ms` / `211,27 ms`), que sofre limitação de cota (*CFS bandwidth throttling* do plano gratuito de 0,1 vCPU).
* Contudo, em **3 amostras isoladas (`0,6%`)** no host local Linux de uso geral (GPOS, com navegador/IDE ativos e uso de swap), ocorreram preempções de escalonamento que elevaram pontualmente o WCET interno a `441,71 ms` (ainda abaixo de 500 ms). Isso ilustra na prática por que kernels GPOS sem patch `PREEMPT_RT` oferecem garantias **Soft Real-Time** (percentis P95/P99 estreitos, mas sujeitos a *outliers* raros de escalonamento).

### 6.3. Impacto Direto na Histerese Anti-Flicker e Experiência do Usuário
Como o `cart_manager.py` exige confirmação por histerese temporal de **`PRESENCE_CONFIRM_FRAMES = 2` quadros consecutivos** para registrar a entrada de um produto e acionar o buzzer (`1 BEEP` no ESP32-CAM):
* **Tempo de Resposta Percebido em Localhost:** $2 \times 78{,}77\text{ ms} \approx \mathbf{157{,}5\text{ ms}}$ — o consumidor solta o produto no cesto e ouve o *beep* instantaneamente.
* **Tempo de Resposta Percebido no Render:** $2 \times 536{,}73\text{ ms} \approx \mathbf{1.073{,}5\text{ ms}}$ ($\approx 1{,}07\text{ s}$ em média, chegando a **$1{,}72\text{ s}$** no WCET), além de reduzir a amostragem efetiva de `12,69 FPS` para apenas `1,86 FPS` (aumentando o risco de um item passar rápido pela borda sem capturar 2 quadros nítidos).

---

## 7. Conclusão Arquitetural

1. **Conformidade Funcional e Soft Real-Time Relaxado ($D = 3000\text{ ms}$):** Ambos os ambientes operaram com **100% de disponibilidade e `0,00%` de violações** frente ao deadline estendido de 3 segundos (`Slack WCET` de `2.554,74 ms` localmente e `2.141,93 ms` no Render), validando a robustez do protocolo WebSocket assíncrono e a otimização de memória para execução do YOLOv8n em containers restritos de 512 MB.
2. **Superioridade Determinística do Processamento de Borda (Edge/Fog Computing):** Para deadlines cognitivos estritos de interação física ($D = 300\text{ ms}$ a $500\text{ ms}$) e taxas nominais de vídeo contínuo ($\ge 10\text{ FPS}$), a execução local/LAN reduz a latência média em **85,3% (`78,77 ms` vs. `536,73 ms`)**, reduz o jitter médio em **70,2% (`16,06 ms` vs. `53,92 ms`)** e sustenta vazão **6,8× superior (`12,69 FPS` vs. `1,86 FPS`)**.
3. **Arquitetura Híbrida Recomendada para Produção em Supermercados:** O experimento comprova quantitativamente que a **inferência de visão computacional e o acionamento do buzzer devem permanecer na borda ou em servidor LAN local da loja** (garantindo feedback $< 200\text{ ms}$), reservando a nuvem pública (Render) para consolidação assíncrona de checkout, pagamentos e dashboard gerencial.
