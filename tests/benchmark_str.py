"""
Benchmark Automatizado de Sistemas em Tempo Real (STR) - SmartCart STR
Disciplina: PET2245 - Sistemas em Tempo Real
Docente: Prof. Dr. Petrucio Ricardo Tavares de Medeiros
Autores: Nattan Ferreira Lopes e Anderson Esmael Da Silva

Mede e gera relatório estatístico completo de desempenho (Localhost vs. Nuvem / Render):
- Latência Ponta a Ponta (E2E / RTT): Média, Desvio Padrão, Mínima, Percentis (P50, P95, P99) e WCET
- Latência de Processamento no Servidor (Decode JPEG + YOLOv8n + Histerese + Encode)
- Overhead de Rede / Transporte (TCP/TLS + Roteamento)
- Jitter E2E e Jitter de Servidor: Médio, Desvio Padrão, Mínimo e Pior Caso (Máximo)
- Previsibilidade, Slack Time, Fator de Utilização Temporal (U%) e Violações de Deadline
  avaliados tanto em D = 3000 ms (projeto) quanto em D = 300 ms / 500 ms (HCI - avaliacao.txt)
"""

import argparse
import asyncio
import json
import math
import platform
import statistics
import time
from datetime import datetime, timezone
from urllib.parse import urlparse

import cv2
import numpy as np
import websockets

DEFAULT_SERVER_BASE = "ws://localhost:8765"
DEFAULT_QUADROS = 200
DEFAULT_FPS = 20.0
DEADLINE_SISTEMA_MS = 3000.0
DEADLINE_HCI_MS = 300.0
DEADLINE_HCI_LIMITE_MS = 500.0


def normalizar_urls_ws(raw_url: str):
    """Converte qualquer URL (http, https, ws, wss) nos endpoints /ws/camera e /ws/dashboard."""
    url = raw_url.strip().rstrip("/")
    if not url.startswith(("ws://", "wss://", "http://", "https://")):
        url = "ws://" + url

    parsed = urlparse(url)
    scheme = "wss" if parsed.scheme in ("wss", "https") else "ws"
    base = f"{scheme}://{parsed.netloc}"
    return f"{base}/ws/camera", f"{base}/ws/dashboard", base


def gerar_quadro_cesto_realista() -> bytes:
    """
    Gera quadro QVGA (320x240) simulando sensor CMOS OV2640 apontado para o cesto,
    incluindo ruído térmico determinístico realista para produzir payload JPEG representativo
    de múltiplos segmentos MTU TCP (~25 a 45 KB).
    """
    rng = np.random.default_rng(42)
    ruido_sensor = rng.integers(18, 68, size=(240, 320, 3), dtype=np.uint8)
    frame = ruido_sensor.copy()

    # Grelha metálica do cesto
    for y in range(0, 240, 24):
        cv2.line(frame, (0, y), (320, y), (85, 88, 92), 1)
    for x in range(0, 320, 24):
        cv2.line(frame, (x, 0), (x, 240), (85, 88, 92), 1)

    # Garrafa de água mineral no cesto
    cv2.rectangle(frame, (65, 48), (118, 185), (230, 205, 165), -1)
    cv2.rectangle(frame, (78, 34), (104, 48), (210, 60, 20), -1)
    cv2.rectangle(frame, (65, 92), (118, 134), (240, 130, 30), -1)
    cv2.putText(frame, "AGUA", (69, 118), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (255, 255, 255), 1)

    # Copo / Caneca no cesto
    cv2.rectangle(frame, (185, 78), (242, 172), (180, 180, 240), -1)
    cv2.ellipse(frame, (242, 125), (14, 22), 0, -90, 90, (180, 180, 240), 4)
    cv2.putText(frame, "COPO", (192, 130), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (40, 40, 120), 1)

    ret, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
    if not ret:
        raise RuntimeError("Falha ao codificar frame JPEG sintético.")
    return buf.tobytes()


def percentil(valores_ordenados, p: float) -> float:
    if not valores_ordenados:
        return 0.0
    k = (len(valores_ordenados) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return valores_ordenados[int(k)]
    return valores_ordenados[f] * (c - k) + valores_ordenados[c] * (k - f)


def calcular_estatisticas_serie(amostras):
    if not amostras:
        return {
            "n": 0, "media": 0.0, "desvio_padrao": 0.0,
            "min": 0.0, "p50": 0.0, "p95": 0.0, "p99": 0.0, "max_wcet": 0.0
        }
    ordenadas = sorted(amostras)
    n = len(amostras)
    media = sum(amostras) / n
    desvio = statistics.pstdev(amostras) if n > 1 else 0.0
    return {
        "n": n,
        "media": round(media, 4),
        "desvio_padrao": round(desvio, 4),
        "min": round(ordenadas[0], 4),
        "p50": round(percentil(ordenadas, 50), 4),
        "p95": round(percentil(ordenadas, 95), 4),
        "p99": round(percentil(ordenadas, 99), 4),
        "max_wcet": round(ordenadas[-1], 4),
    }


def calcular_jitters(latencias):
    if len(latencias) < 2:
        return []
    return [abs(latencias[i] - latencias[i - 1]) for i in range(1, len(latencias))]


def avaliar_deadline(latencias, deadline_ms: float):
    if not latencias:
        return {}
    wcet = max(latencias)
    media = sum(latencias) / len(latencias)
    violacoes = sum(1 for x in latencias if x > deadline_ms)
    taxa_violacao_pct = (violacoes / len(latencias)) * 100.0
    slack_wcet = deadline_ms - wcet
    slack_medio = deadline_ms - media
    utilizacao_wcet_pct = (wcet / deadline_ms) * 100.0
    utilizacao_media_pct = (media / deadline_ms) * 100.0
    return {
        "deadline_ms": deadline_ms,
        "wcet_ms": round(wcet, 4),
        "slack_wcet_ms": round(slack_wcet, 4),
        "slack_medio_ms": round(slack_medio, 4),
        "utilizacao_wcet_pct": round(utilizacao_wcet_pct, 4),
        "utilizacao_media_pct": round(utilizacao_media_pct, 4),
        "violacoes": violacoes,
        "taxa_violacao_pct": round(taxa_violacao_pct, 4),
        "atende_estrito": violacoes == 0
    }


async def receber_ack_frame(ws, timeout_s: float = 30.0):
    """Aguarda a confirmação ACK_FRAME do quadro atual, registrando tamanho do pacote de retorno."""
    while True:
        raw = await asyncio.wait_for(ws.recv(), timeout=timeout_s)
        tamanho_bytes = len(raw.encode("utf-8")) if isinstance(raw, str) else len(raw)
        dados = json.loads(raw)
        if dados.get("evento") == "ACK_FRAME":
            return dados, tamanho_bytes


async def executar_benchmark(
    raw_url: str = DEFAULT_SERVER_BASE,
    num_quadros: int = DEFAULT_QUADROS,
    fps_nominal: float = DEFAULT_FPS,
    warmup_quadros: int = 5,
    label: str = "local",
    output_json: str = None,
):
    ws_cam_url, ws_dash_url, base_url = normalizar_urls_ws(raw_url)
    periodo_nominal_s = 1.0 / fps_nominal

    print("=" * 72)
    print("  BENCHMARK DE SISTEMAS EM TEMPO REAL (STR) - SMARTCART STR")
    print("  Disciplina: PET2245 - Sistemas em Tempo Real")
    print("  Docente: Prof. Dr. Petrucio Ricardo Tavares de Medeiros")
    print("  Autores: Nattan Ferreira Lopes e Anderson Esmael Da Silva")
    print("-" * 72)
    print(f"  Ambiente Avaliado: {label.upper()} ({base_url})")
    print(f"  Amostras Medidas:  {num_quadros} ciclos @ {fps_nominal:.1f} FPS (T = {periodo_nominal_s*1000:.2f} ms)")
    print("=" * 72)

    buffer_jpeg = gerar_quadro_cesto_realista()
    tamanho_frame_bytes = len(buffer_jpeg)
    print(f"[PACOTE] Frame JPEG QVGA gerado: {tamanho_frame_bytes} bytes ({tamanho_frame_bytes / 1024:.2f} KB)")

    tempos_e2e_ms = []
    tempos_proc_srv_ms = []
    tempos_rede_ms = []
    tempos_warmup_ms = []
    tamanhos_ack_bytes = []
    periodos_reais_ms = []

    t_inicio_experimento_wall = time.perf_counter_ns()

    try:
        t_hs_ini = time.perf_counter_ns()
        async with websockets.connect(
            ws_cam_url,
            subprotocols=["arduino"],
            max_size=10 * 1024 * 1024,
            open_timeout=120,
            ping_interval=20,
            ping_timeout=30,
        ) as ws:
            t_hs_fim = time.perf_counter_ns()
            handshake_ms = (t_hs_fim - t_hs_ini) / 1_000_000.0
            print(f"[REDE] Handshake WebSocket concluído em {handshake_ms:.2f} ms")

            # Handshake de Borda com solicitação de ACK por frame
            await ws.send(json.dumps({
                "tipo": "DISPOSITIVO_BORDA",
                "id": f"BENCHMARK-STR-{label.upper()}",
                "ack_frames": True
            }))

            # Fase de Warm-up (aquece caches de rede/TLS e inferência)
            if warmup_quadros > 0:
                print(f"[WARMUP] Executando {warmup_quadros} quadros de aquecimento...")
                for _ in range(warmup_quadros):
                    tw0 = time.perf_counter_ns()
                    await ws.send(buffer_jpeg)
                    await receber_ack_frame(ws)
                    tw1 = time.perf_counter_ns()
                    tempos_warmup_ms.append((tw1 - tw0) / 1_000_000.0)

            # Zera contadores acumulados no servidor antes da bateria oficial
            await ws.send(json.dumps({"tipo": "RESET_TELEMETRIA"}))
            while True:
                resp_reset = json.loads(await asyncio.wait_for(ws.recv(), timeout=15.0))
                if resp_reset.get("evento") == "ACK_RESET":
                    break

            print(f"[BENCHMARK] Iniciando coleta monotônica de {num_quadros} ciclos STR...")
            t_inicio_coleta_ns = time.perf_counter_ns()
            ultimo_disparo_ns = None

            for i in range(num_quadros):
                t_envio_ns = time.perf_counter_ns()
                if ultimo_disparo_ns is not None:
                    periodos_reais_ms.append((t_envio_ns - ultimo_disparo_ns) / 1_000_000.0)
                ultimo_disparo_ns = t_envio_ns

                await ws.send(buffer_jpeg)
                ack, ack_bytes = await receber_ack_frame(ws)
                t_chegada_ns = time.perf_counter_ns()

                rtt_e2e = (t_chegada_ns - t_envio_ns) / 1_000_000.0
                proc_srv = float(ack.get("proc_ms", 0.0))
                rede_est = max(0.0, rtt_e2e - proc_srv)

                tempos_e2e_ms.append(rtt_e2e)
                tempos_proc_srv_ms.append(proc_srv)
                tempos_rede_ms.append(rede_est)
                tamanhos_ack_bytes.append(ack_bytes)

                # Mantém cadência periódica T = 50 ms quando E2E < T
                decorrido_s = (t_chegada_ns - t_envio_ns) / 1_000_000_000.0
                espera_s = periodo_nominal_s - decorrido_s
                if espera_s > 0:
                    await asyncio.sleep(espera_s)

                passo_log = max(1, num_quadros // 5)
                if (i + 1) % passo_log == 0 or (i + 1) == num_quadros:
                    print(
                        f"  -> Ciclo {i + 1:3d}/{num_quadros} | "
                        f"E2E: {rtt_e2e:7.2f} ms | Servidor: {proc_srv:6.2f} ms | Rede: {rede_est:6.2f} ms"
                    )

            t_fim_coleta_ns = time.perf_counter_ns()
            duracao_coleta_s = (t_fim_coleta_ns - t_inicio_coleta_ns) / 1_000_000_000.0
            fps_efetivo = num_quadros / duracao_coleta_s if duracao_coleta_s > 0 else 0.0

    except Exception as e:
        print(f"[BENCHMARK] Erro durante benchmark em {ws_cam_url}: {e}")
        raise

    # Consulta métricas consolidadas diretamente pelo servidor (/ws/dashboard)
    telemetria_servidor_raw = {}
    try:
        async with websockets.connect(ws_dash_url, open_timeout=20) as ws_dash:
            msg = await asyncio.wait_for(ws_dash.recv(), timeout=15.0)
            dados = json.loads(msg)
            telemetria_servidor_raw = dados.get("telemetria", {})
    except Exception as e:
        print(f"[AVISO] Não foi possível consultar /ws/dashboard: {e}")

    t_fim_experimento_wall = time.perf_counter_ns()

    jitters_e2e_ms = calcular_jitters(tempos_e2e_ms)
    jitters_srv_ms = calcular_jitters(tempos_proc_srv_ms)

    stats_e2e = calcular_estatisticas_serie(tempos_e2e_ms)
    stats_jit_e2e = calcular_estatisticas_serie(jitters_e2e_ms)
    stats_srv = calcular_estatisticas_serie(tempos_proc_srv_ms)
    stats_jit_srv = calcular_estatisticas_serie(jitters_srv_ms)
    stats_rede = calcular_estatisticas_serie(tempos_rede_ms)
    stats_periodo = calcular_estatisticas_serie(periodos_reais_ms)

    admissibilidade_3000 = avaliar_deadline(tempos_e2e_ms, DEADLINE_SISTEMA_MS)
    admissibilidade_500 = avaliar_deadline(tempos_e2e_ms, DEADLINE_HCI_LIMITE_MS)
    admissibilidade_300 = avaliar_deadline(tempos_e2e_ms, DEADLINE_HCI_MS)

    ack_medio_bytes = sum(tamanhos_ack_bytes) / len(tamanhos_ack_bytes) if tamanhos_ack_bytes else 0.0

    relatorio = {
        "metadados": {
            "ambiente": label,
            "url_servidor": base_url,
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "plataforma_cliente": platform.platform(),
            "python_cliente": platform.python_version(),
            "num_quadros": num_quadros,
            "fps_nominal": fps_nominal,
            "periodo_nominal_ms": round(periodo_nominal_s * 1000.0, 2),
            "fps_efetivo_medido": round(fps_efetivo, 2),
            "duracao_coleta_s": round(duracao_coleta_s, 3),
            "duracao_total_s": round((t_fim_experimento_wall - t_inicio_experimento_wall) / 1e9, 3),
        },
        "conexao_e_pacotes": {
            "handshake_ws_ms": round(handshake_ms, 4),
            "warmup_primeiro_quadro_ms": round(tempos_warmup_ms[0], 4) if tempos_warmup_ms else 0.0,
            "warmup_media_ms": round(sum(tempos_warmup_ms) / len(tempos_warmup_ms), 4) if tempos_warmup_ms else 0.0,
            "tamanho_frame_jpeg_bytes": tamanho_frame_bytes,
            "tamanho_frame_jpeg_kb": round(tamanho_frame_bytes / 1024.0, 2),
            "tamanho_ack_medio_bytes": round(ack_medio_bytes, 1),
        },
        "latencia_ponta_a_ponta_ms": stats_e2e,
        "jitter_ponta_a_ponta_ms": stats_jit_e2e,
        "latencia_processamento_servidor_ms": stats_srv,
        "jitter_processamento_servidor_ms": stats_jit_srv,
        "overhead_rede_transporte_ms": stats_rede,
        "periodo_amostragem_real_ms": stats_periodo,
        "analise_deadlines": {
            "sistema_3000ms": admissibilidade_3000,
            "hci_tolerancia_500ms": admissibilidade_500,
            "hci_imediato_300ms": admissibilidade_300,
        },
        "telemetria_interna_servidor": telemetria_servidor_raw,
        "series_amostras": {
            "latencia_e2e_ms": [round(x, 4) for x in tempos_e2e_ms],
            "jitter_e2e_ms": [round(x, 4) for x in jitters_e2e_ms],
            "latencia_servidor_ms": [round(x, 4) for x in tempos_proc_srv_ms],
            "overhead_rede_ms": [round(x, 4) for x in tempos_rede_ms],
        },
    }

    print("\n" + "=" * 72)
    print(f"  RELATÓRIO DE DESEMPENHO STR — AMBIENTE: {label.upper()}")
    print("=" * 72)
    print(f"  • Amostras Processadas (N):         {num_quadros} quadros")
    print(f"  • Payload Frame JPEG / ACK JSON:    {tamanho_frame_bytes} B ({tamanho_frame_bytes/1024:.2f} KB) / {ack_medio_bytes:.0f} B")
    print(f"  • Tempo de Handshake WS/TLS:        {handshake_ms:.2f} ms")
    print(f"  • Vazão Efetiva Sustentada:         {fps_efetivo:.2f} FPS (Nominal: {fps_nominal:.1f} FPS)")
    print("-" * 72)
    print("  [1] LATÊNCIA PONTA A PONTA (E2E = Envio + Inferência + Retorno ACK)")
    print(f"      - Média:                        {stats_e2e['media']:.4f} ms")
    print(f"      - Desvio Padrão:                {stats_e2e['desvio_padrao']:.4f} ms")
    print(f"      - Mínima / Mediana (P50):       {stats_e2e['min']:.4f} ms / {stats_e2e['p50']:.4f} ms")
    print(f"      - Percentis P95 / P99:          {stats_e2e['p95']:.4f} ms / {stats_e2e['p99']:.4f} ms")
    print(f"      - Pior Caso Medido (WCET E2E):  {stats_e2e['max_wcet']:.4f} ms")
    print("-" * 72)
    print("  [2] JITTER PONTA A PONTA (|L_i - L_{i-1}|)")
    print(f"      - Jitter Médio:                 {stats_jit_e2e['media']:.4f} ms")
    print(f"      - Desvio Padrão do Jitter:      {stats_jit_e2e['desvio_padrao']:.4f} ms")
    print(f"      - Jitter Mínimo:                {stats_jit_e2e['min']:.4f} ms")
    print(f"      - Pior Caso de Jitter (Máx):    {stats_jit_e2e['max_wcet']:.4f} ms")
    print("-" * 72)
    print("  [3] DECOMPOSIÇÃO: SERVIDOR (CPU/YOLO) vs. REDE (TCP/TLS/WAN)")
    print(f"      - Processamento Servidor Médio: {stats_srv['media']:.4f} ms (WCET: {stats_srv['max_wcet']:.4f} ms)")
    print(f"      - Jitter Interno Servidor:      {stats_jit_srv['media']:.4f} ms (Máx:  {stats_jit_srv['max_wcet']:.4f} ms)")
    print(f"      - Transporte de Rede Médio:     {stats_rede['media']:.4f} ms (Máx:  {stats_rede['max_wcet']:.4f} ms)")
    print("-" * 72)
    print("  [4] ADMISSIBILIDADE TEMPORAL E DEADLINES")
    print(
        f"      - D = 3000 ms (Sistema): Slack WCET = {admissibilidade_3000['slack_wcet_ms']:.2f} ms | "
        f"U = {admissibilidade_3000['utilizacao_wcet_pct']:.2f}% | "
        f"Violações: {admissibilidade_3000['violacoes']}/{num_quadros} ({admissibilidade_3000['taxa_violacao_pct']:.2f}%)"
    )
    print(
        f"      - D =  300 ms (HCI):     Slack WCET = {admissibilidade_300['slack_wcet_ms']:.2f} ms | "
        f"U = {admissibilidade_300['utilizacao_wcet_pct']:.2f}% | "
        f"Violações: {admissibilidade_300['violacoes']}/{num_quadros} ({admissibilidade_300['taxa_violacao_pct']:.2f}%)"
    )
    print("=" * 72)

    if admissibilidade_3000["violacoes"] == 0:
        print("  CLASSIFICAÇÃO STR (D=3000ms): PREVISÍVEL (SOFT REAL-TIME GARANTIDO) ✅")
    else:
        print("  CLASSIFICAÇÃO STR (D=3000ms): DEGRADAÇÃO COM VIOLAÇÕES DE DEADLINE ⚠️")
    print("=" * 72)

    if output_json:
        with open(output_json, "w", encoding="utf-8") as f:
            json.dump(relatorio, f, indent=2, ensure_ascii=False)
        print(f"[ARQUIVO] Dados experimentais salvos em: {output_json}")

    return relatorio


def main():
    parser = argparse.ArgumentParser(description="Benchmark STR Ponta a Ponta - SmartCart STR")
    parser.add_argument("--url", default=DEFAULT_SERVER_BASE, help="URL base do servidor (ex: ws://localhost:8765 ou https://app.onrender.com)")
    parser.add_argument("--frames", type=int, default=DEFAULT_QUADROS, help="Quantidade de quadros de medição")
    parser.add_argument("--fps", type=float, default=DEFAULT_FPS, help="Taxa de quadros nominal (FPS)")
    parser.add_argument("--warmup", type=int, default=5, help="Quadros de aquecimento pré-medição")
    parser.add_argument("--label", default="local", help="Identificador do ambiente (ex: local, render)")
    parser.add_argument("--output", default=None, help="Caminho para salvar relatório JSON completo")
    args = parser.parse_args()

    asyncio.run(
        executar_benchmark(
            raw_url=args.url,
            num_quadros=args.frames,
            fps_nominal=args.fps,
            warmup_quadros=args.warmup,
            label=args.label,
            output_json=args.output,
        )
    )


if __name__ == "__main__":
    main()
