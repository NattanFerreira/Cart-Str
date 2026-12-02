# Comparativo Experimental: Servidor Local (Localhost) vs. Nuvem (Render)

> **Projeto:** SmartCart STR — Carrinho de Supermercado Inteligente em Tempo Real  
> **Disciplina:** PET2245 – Sistemas em Tempo Real  
> **Docente:** Prof. Dr. Petrucio Ricardo Tavares de Medeiros  
> **Autores:** Nattan Ferreira Lopes e Anderson Esmael Da Silva  
> **Data da Coleta:** 01/12/2026  
> **Ambientes Testados:** `ws://127.0.0.1:8765` (Localhost) vs. `wss://smartcart-str.onrender.com` (Render Free Tier)

---

## 1. Objetivo do Experimento

O **SmartCart STR** utiliza uma câmera acoplada ao cesto do carrinho e um modelo de visão computacional (**YOLOv8n**) para identificar automaticamente a inserção e a retirada de produtos, atualizando o subtotal da compra e emitindo sinalização sonora (*beep*).

Para avaliar a viabilidade temporal sob a ótica de **Sistemas em Tempo Real (STR)**, implantamos **exatamente o mesmo código de servidor** em dois cenários distintos:
1. **Localhost (Processamento Local / Borda):** servidor em execução na mesma máquina/rede local, sem travessia de internet pública.
2. **Nuvem Pública (Render):** servidor hospedado remotamente em infraestrutura gratuita de nuvem (`smartcart-str.onrender.com`).

**Questão avaliada:** verificar se o processamento contínuo de vídeo e o feedback imediato ao consumidor podem operar remotamente em nuvem pública ou se exigem processamento local/borda (*Edge/LAN*).

---

## 2. Metodologia Experimental

O ensaio foi conduzido pelo instrumentador automatizado `benchmark_str.py`, aplicando rigorosamente as mesmas condições de contorno nos dois ambientes:

* **Carga de entrada padronizada:** quadro JPEG na resolução `320x240` (QVGA) de **24,07 KB** (24643 bytes), gerado com semente determinística para simular o cesto com produtos.
* **Fase de aquecimento (*Warm-up*):** execução prévia de **5 quadros descartados** seguida de reset dos acumuladores (`RESET_TELEMETRIA`), eliminando custos transitórios de inicialização.
* **Amostragem periódica:** transmissão de **200 ciclos consecutivos** com taxa nominal configurada em **20 FPS** (período nominal $T = 50\text{ ms}$).
* **Instrumentação e isolamento de rede:**
  1. O cliente registra o instante de envio com relógio monotônico de alta resolução (`time.perf_counter_ns`).
  2. O servidor decodifica o JPEG, executa a inferência **YOLOv8n**, atualiza a máquina de estados com histerese e retorna uma confirmação curta (`ACK_FRAME`, ~65 bytes) contendo sua duração interna (`proc_ms`).
  3. A partir da diferença entre o tempo total de ida e volta (`E2E`) e o tempo interno do servidor (`proc_ms`), isola-se o custo exclusivo de transporte de rede sem depender de sincronização de relógio entre as máquinas.

### Definição das Métricas Avaliadas
* **Latência Ponta a Ponta (E2E):** tempo total decorrido entre o envio do quadro e a recepção da confirmação do servidor.
* **Mediana (P50):** valor central da distribuição (50% das amostras apresentam latência igual ou inferior).
* **Pior Caso Medido (*WCET — Worst-Case Execution Time*):** maior latência registrada entre os 200 ciclos avaliados.
* **Jitter:** variação absoluta de latência entre ciclos consecutivos ($|L_i - L_{i-1}|$), indicando o grau de estabilidade temporal.
* **Deadlines Avaliados:** **3000 ms** como prazo operacional global do sistema e **500 ms** como limiar ergonômico de percepção humana (interação fluida).
* **Folga Temporal (*Slack Time*):** margem residual até o prazo limite ($	ext{Deadline} - 	ext{WCET}$).

---

## 3. Resultados Consolidados (200 Ciclos)

| Métrica Avaliada | Localhost (PC Local) | Nuvem (Render) | Observação Técnica / Impacto |
| :--- | :---: | :---: | :--- |
| **Conexão Inicial (*Handshake*)** | 65,03 ms | 1495,15 ms | Sobrecarga de estabelecimento TCP + negociação TLS na nuvem |
| **Latência Média Ponta a Ponta** | **82,44 ms** | **550,18 ms** | Latência média **6,67× superior** no ambiente em nuvem |
| **Mediana (P50)** | 73,97 ms | 516,05 ms | Metade dos ciclos locais conclui abaixo de 74 ms |
| **Pior Caso Medido (*WCET*)** | **481,55 ms** | **2905,58 ms** | Pior caso na nuvem **6,03× superior** por oscilação de rede |
| **Jitter Médio** | **19,65 ms** | **86,83 ms** | Dispersão temporal **4,42× maior** na internet pública |
| **Processamento no Servidor** | 80,07 ms (97,1%) | 156,59 ms (28,5%) | Menor desempenho na CPU compartilhada do plano gratuito |
| **Transporte de Rede / Internet** | **2,37 ms (2,9%)** | **393,59 ms (71,5%)** | Custo médio de rede **166× superior** no ambiente remoto |
| **Vazão Efetiva Sustentada (*FPS*)** | **12,13 FPS** | **1,82 FPS** | Redução de **85,0%** na taxa de amostragem sustentada |
| **Tempo de Confirmação Sonora (2 quadros)** | **~165 ms** | **~1,10 s (1100 ms)** | Resposta imediata localmente vs. atraso perceptível na nuvem |
| **Violações de Deadline Global (3000 ms)** | **0 / 200 (0,00%)** | **0 / 200 (0,00%)** | Ambos atendem ao limite global sem perda de deadline |
| **Folga Temporal no WCET (p/ 3000 ms)** | **2518,45 ms** | **94,42 ms** | Margem ampla local (> 2,5 s) vs. margem estreita na nuvem (94 ms) |
| **Violações no Limiar Humano (500 ms)** | **0 / 200 (0,00%)** | **155 / 200 (77,50%)** | Nuvem excede o limiar de resposta imediata na maioria dos ciclos |

---

## 4. Análise Gráfica de Desempenho

### 4.1. Série Temporal de Latência e Cumprimento de Deadlines

![Comparativo de Latência e Prazos](graficos_str/grafico_1_latencia_prazos.png)

**Análise Temporal:** No painel **(A)**, a execução em **Localhost** mantém perfil estável em torno de **82,4 ms**, integralmente abaixo do limiar ergonômico de **500 ms**. Na **Nuvem (Render)**, o patamar médio eleva-se para **550,2 ms**, superando 500 ms em **77,50%** dos ciclos e registrando um pico transitório de **2906 ms**. No painel **(B)**, verifica-se que ambos preservam 0% de violações frente ao deadline global de **3000 ms**, porém com margem residual reduzida a apenas **94 ms** na nuvem.

---

### 4.2. Decomposição da Latência: Processamento vs. Rede

![Decomposição Servidor vs Rede](graficos_str/grafico_2_onde_vai_o_tempo.png)

**Análise de Gargalo:** Em **Localhost**, o transporte via interface local consome apenas **2,37 ms (2,9%)**, concentrando **97,1%** do tempo na inferência neural YOLOv8n. Na **Nuvem Pública**, observa-se uma **inversão de gargalo**: embora a inferência em CPU compartilhada suba para **156,59 ms**, a travessia de rede pública somada à criptografia TLS (`wss://`) passa a dominar o ciclo com **393,59 ms (71,5% do tempo total)**.

---

### 4.3. Estabilidade Temporal (*Jitter*) e Vazão Sustentada (FPS)

![Estabilidade Jitter e FPS](graficos_str/grafico_3_estabilidade_e_fps.png)

**Impacto na Estabilidade e Operação:** O roteamento em internet aberta eleva o *jitter* médio de **19,65 ms** para **86,83 ms**, reduzindo a previsibilidade temporal e limitando a vazão sustentada a **1,82 FPS** (contra **12,13 FPS** localmente). Como a histerese de entrada exige **2 quadros consecutivos** para confirmar um item, o tempo até o *beep* passa de **~165 ms** em Localhost para **~1,10 s** na nuvem.

---

## 5. Conclusão de Engenharia

1. **Admissibilidade Global ($D = 3000\text{ ms}$):** ambos os ambientes cumpriram o deadline operacional do sistema com **0% de violações**, validando a robustez funcional do protocolo.
2. **Qualidade de Interação ($D_{\text{HCI}} = 500\text{ ms}$):** o processamento local garantiu **0% de violações** e resposta imediata, enquanto a nuvem pública excedeu 500 ms em **77,50%** das amostras devido à predominância da latência de rede (71,5%).
3. **Decisão Arquitetural:** para operação real em varejo, a inferência de visão computacional e o acionamento sonoro devem permanecer **na borda ou em servidor local (Edge / LAN)**, destinando a **nuvem** exclusivamente à persistência assíncrona e gestão administrativa.
