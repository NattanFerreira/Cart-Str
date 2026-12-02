"""
Cliente de Câmera Otimizado para Nuvem (Render) - SmartCart STR
Disciplina: PET2245 - Sistemas em Tempo Real
Docente: Prof. Dr. Petrucio Ricardo Tavares de Medeiros
Autores: Nattan Ferreira Lopes e Anderson Esmael Da Silva

Conecta a Webcam do PC ou o Cesto Virtual diretamente ao servidor na nuvem
(por padrão: wss://smartcart-str.onrender.com/ws/camera).

Aplica controle de fluxo Firm Real-Time (buffer depth = 1 / drop-tail via ACK_FRAME):
- Mantém a captura local da webcam e o teclado fluidos a 25 FPS;
- Só despacha um novo quadro para a nuvem quando o servidor confirma o anterior,
  eliminando acúmulo de fila TCP (bufferbloat) durante a demonstração em aula.

Teclas interativas (no modo --virtual):
  [1] Colocar / Retirar Garrafa de Água Mineral
  [2] Colocar / Retirar Copo / Caneca
  [3] Colocar / Retirar Smartphone
  [4] Colocar todos os 3 produtos
  [0] Esvaziar cesto (carrinho vazio)
  [Q] Encerrar cliente
"""

import os
import sys

if sys.platform.startswith("linux"):
    os.environ.setdefault("QT_QPA_PLATFORM", "xcb")

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import argparse
import asyncio
import json
import time
from urllib.parse import urlparse

import cv2
import numpy as np
import websockets

DEFAULT_CLOUD_URL = "wss://smartcart-str.onrender.com/ws/camera"
LOCAL_PREVIEW_FPS = 25
FRAME_INTERVAL = 1.0 / LOCAL_PREVIEW_FPS
ACK_SAFETY_TIMEOUT_S = 8.0


def normalizar_url_camera(raw_url: str) -> str:
    """Aceita https://, http://, wss:// ou ws:// e garante o sufixo /ws/camera."""
    url = raw_url.strip().rstrip("/")
    if not url.startswith(("ws://", "wss://", "http://", "https://")):
        url = "wss://" + url

    parsed = urlparse(url)
    scheme = "wss" if parsed.scheme in ("wss", "https") else "ws"
    path = parsed.path.rstrip("/")
    if not path or path == "/":
        path = "/ws/camera"
    elif not path.endswith("/ws/camera"):
        path = path + "/ws/camera"

    return f"{scheme}://{parsed.netloc}{path}"


class CameraCestoNuvemClient:
    def __init__(
        self,
        server_url: str = DEFAULT_CLOUD_URL,
        camera_id: int = 0,
        use_virtual: bool = False,
        width: int = 320,
        height: int = 240,
        show_preview: bool = True,
        jpeg_quality: int = 72,
    ):
        self.server_url = normalizar_url_camera(server_url)
        self.camera_id = camera_id
        self.use_virtual = use_virtual
        self.width = width
        self.height = height
        self.show_preview = show_preview
        self.jpeg_quality = jpeg_quality
        self.cap = None
        self.running = True

        # Controle Firm Real-Time (máximo de 1 quadro em trânsito para não acumular fila)
        self.aguardando_ack = False
        self.t_ultimo_envio = 0.0
        self.ultimo_rtt_ms = 0.0
        self.ultimo_proc_srv_ms = 0.0
        self.quadros_descartados_local = 0

        # Estado do cesto virtual
        self.cesto_garrafa = True
        self.cesto_copo = False
        self.cesto_celular = False

        self.pos_x_garrafa = 40
        self.pos_x_copo = 210
        self.pos_x_celular = 125
        self.dir_garrafa = 1
        self.dir_copo = -1

        self.ultimo_feedback = "Conectado na Nuvem (Sem Fila)"
        self.tempo_feedback = time.time()

    def inicializar_dispositivo(self):
        if not self.use_virtual:
            print(f"[CAM-NUVEM] Tentando abrir webcam de índice {self.camera_id}...")
            self.cap = cv2.VideoCapture(self.camera_id)
            if not self.cap.isOpened():
                print(f"[CAM-NUVEM] AVISO: Webcam {self.camera_id} não encontrada.")
                print("[CAM-NUVEM] Ativando automaticamente o MODO DE CESTO VIRTUAL!")
                self.use_virtual = True
            else:
                self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
                self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
                self.cap.set(cv2.CAP_PROP_FPS, LOCAL_PREVIEW_FPS)
                self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                print(f"[CAM-NUVEM] Webcam conectada ({self.width}x{self.height})!")

    def gerar_frame_cesto_virtual(self) -> np.ndarray:
        frame = np.full((self.height, self.width, 3), 32, dtype=np.uint8)

        for y in range(0, self.height, 24):
            cv2.line(frame, (0, y), (self.width, y), (50, 52, 54), 1)
        for x in range(0, self.width, 24):
            cv2.line(frame, (x, 0), (x, self.height), (50, 52, 54), 1)

        cv2.rectangle(frame, (2, 2), (self.width - 2, self.height - 2), (70, 75, 80), 2)

        if self.cesto_garrafa:
            self.pos_x_garrafa += self.dir_garrafa
            if self.pos_x_garrafa > 105 or self.pos_x_garrafa < 35:
                self.dir_garrafa *= -1
            gx = self.pos_x_garrafa
            gy = int(self.height * 0.22)
            cv2.ellipse(frame, (gx + 22, gy + 120), (28, 8), 0, 0, 360, (20, 20, 20), -1)
            cv2.rectangle(frame, (gx, gy), (gx + 46, gy + 115), (235, 215, 170), -1)
            cv2.rectangle(frame, (gx + 12, gy - 12), (gx + 34, gy), (210, 60, 20), -1)
            cv2.rectangle(frame, (gx, gy + 38), (gx + 46, gy + 75), (245, 130, 30), -1)
            cv2.putText(frame, "AGUA", (gx + 4, gy + 60), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (255, 255, 255), 1)

        if self.cesto_copo:
            self.pos_x_copo += self.dir_copo
            if self.pos_x_copo > 235 or self.pos_x_copo < 155:
                self.dir_copo *= -1
            cx = self.pos_x_copo
            cy = int(self.height * 0.30)
            cv2.ellipse(frame, (cx + 25, cy + 98), (26, 8), 0, 0, 360, (20, 20, 20), -1)
            cv2.rectangle(frame, (cx, cy + 15), (cx + 50, cy + 95), (180, 180, 240), -1)
            cv2.ellipse(frame, (cx + 50, cy + 55), (14, 22), 0, -90, 90, (180, 180, 240), 4)
            cv2.ellipse(frame, (cx + 25, cy + 15), (25, 7), 0, 0, 360, (220, 220, 255), -1)
            cv2.putText(frame, "COPO", (cx + 5, cy + 60), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (40, 40, 120), 1)

        if self.cesto_celular:
            px = self.pos_x_celular
            py = int(self.height * 0.35)
            cv2.ellipse(frame, (px + 22, py + 75), (25, 7), 0, 0, 360, (18, 18, 18), -1)
            cv2.rectangle(frame, (px, py), (px + 44, py + 74), (25, 25, 25), -1)
            cv2.rectangle(frame, (px, py), (px + 44, py + 74), (160, 160, 160), 1)
            cv2.rectangle(frame, (px + 3, py + 4), (px + 41, py + 70), (75, 40, 20), -1)
            cv2.circle(frame, (px + 22, py + 7), 2, (15, 15, 15), -1)
            cv2.putText(frame, "12:00", (px + 7, py + 26), cv2.FONT_HERSHEY_SIMPLEX, 0.32, (255, 255, 255), 1)
            cv2.putText(frame, "PHONE", (px + 5, py + 48), cv2.FONT_HERSHEY_SIMPLEX, 0.30, (0, 255, 120), 1)

        if not self.cesto_garrafa and not self.cesto_copo and not self.cesto_celular:
            cv2.putText(frame, "[CESTO VAZIO - NENHUM ITEM]", (24, int(self.height * 0.5)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.48, (120, 120, 120), 1)

        return frame

    async def escutar_respostas_servidor(self, ws):
        """Recebe tanto eventos de Beep quanto o ACK_FRAME que libera o envio do próximo quadro."""
        try:
            async for resposta in ws:
                dados = json.loads(resposta)
                evento = dados.get("evento")

                if evento == "ACK_FRAME":
                    agora = time.perf_counter()
                    if self.t_ultimo_envio > 0:
                        self.ultimo_rtt_ms = (agora - self.t_ultimo_envio) * 1000.0
                    self.ultimo_proc_srv_ms = float(dados.get("proc_ms", 0.0))
                    self.aguardando_ack = False

                elif evento == "PRODUTO_REGISTRADO":
                    prod = dados.get("produto", "Item")
                    self.ultimo_feedback = f"BEEP 1x: '{prod}' ADICIONADO!"
                    self.tempo_feedback = time.time()
                    print(f"[NUVEM -> BORDA] >>> 🔔 BEEP 1x: Item colocado no carrinho -> {prod}")

                elif evento == "PRODUTO_REMOVIDO":
                    prod = dados.get("produto", "Item")
                    self.ultimo_feedback = f"BEEP 2x: '{prod}' REMOVIDO!"
                    self.tempo_feedback = time.time()
                    print(f"[NUVEM -> BORDA] <<< 🔔🔔 BEEP 2x: Item retirado do carrinho -> {prod}")
        except Exception:
            self.aguardando_ack = False

    async def loop_captura_e_transmissao(self, ws):
        print("[CAM-NUVEM] Streaming inteligente (Drop-Tail / Sem Fila) iniciado!")
        self.aguardando_ack = False
        tarefa_rx = asyncio.create_task(self.escutar_respostas_servidor(ws))

        try:
            while self.running:
                t_inicio = time.perf_counter()

                # 1. Lê SEMPRE o quadro mais recente da câmera para não atrasar o buffer local
                if self.use_virtual:
                    frame = self.gerar_frame_cesto_virtual()
                else:
                    ret, frame = self.cap.read()
                    if not ret:
                        print("[CAM-NUVEM] Falha na captura da webcam. Alternando para cesto virtual.")
                        self.use_virtual = True
                        continue
                    frame = cv2.resize(frame, (self.width, self.height))

                # Destrava segurança caso um pacote se perca na internet
                if self.aguardando_ack and (t_inicio - self.t_ultimo_envio) > ACK_SAFETY_TIMEOUT_S:
                    self.aguardando_ack = False

                # 2. Política Firm Real-Time: só envia se a nuvem já terminou o quadro anterior
                if not self.aguardando_ack:
                    ret_enc, buf = cv2.imencode(
                        ".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), self.jpeg_quality]
                    )
                    if ret_enc:
                        self.aguardando_ack = True
                        self.t_ultimo_envio = time.perf_counter()
                        await ws.send(buf.tobytes())
                else:
                    self.quadros_descartados_local += 1

                # 3. Preview local fluido (com telemetria de RTT da nuvem na tela)
                if self.show_preview:
                    preview = frame.copy()

                    # Barra superior com RTT ao vivo da nuvem
                    cv2.rectangle(preview, (0, 0), (self.width, 22), (18, 22, 32), -1)
                    status_rtt = (
                        f"NUVEM | RTT: {self.ultimo_rtt_ms:.0f}ms (Srv: {self.ultimo_proc_srv_ms:.0f}ms)"
                        if self.ultimo_rtt_ms > 0
                        else "NUVEM | Sincronizando 1o quadro..."
                    )
                    cv2.putText(preview, status_rtt, (6, 15),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.36, (80, 220, 255), 1)

                    if time.time() - self.tempo_feedback < 2.5:
                        cv2.putText(preview, f">> {self.ultimo_feedback}", (6, 38),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.38, (0, 255, 160), 1)

                    if self.use_virtual:
                        cv2.rectangle(preview, (0, self.height - 22), (self.width, self.height), (20, 20, 20), -1)
                        cv2.putText(preview, "[1] Garrafa | [2] Copo | [3] Celular | [4] Todos | [0] Vazio | [Q] Sair",
                                    (4, self.height - 7), cv2.FONT_HERSHEY_SIMPLEX, 0.28, (190, 190, 190), 1)

                    try:
                        cv2.imshow("SmartCart STR - Camera Nuvem (Render)", preview)
                        key = cv2.waitKey(1) & 0xFF
                    except cv2.error:
                        print("[CAM-NUVEM] AVISO: OpenCV sem suporte a janela (headless). Continuando sem preview.")
                        self.show_preview = False
                        key = -1

                    if key in (ord("q"), ord("Q"), 27):
                        self.running = False
                        break
                    elif key == ord("1"):
                        self.cesto_garrafa = not self.cesto_garrafa
                        print(f"[SIMULADOR] Garrafa no cesto: {self.cesto_garrafa}")
                    elif key == ord("2"):
                        self.cesto_copo = not self.cesto_copo
                        print(f"[SIMULADOR] Copo/Caneca no cesto: {self.cesto_copo}")
                    elif key == ord("3"):
                        self.cesto_celular = not self.cesto_celular
                        print(f"[SIMULADOR] Smartphone no cesto: {self.cesto_celular}")
                    elif key == ord("4"):
                        self.cesto_garrafa = True
                        self.cesto_copo = True
                        self.cesto_celular = True
                        print("[SIMULADOR] Todos os 3 produtos no cesto!")
                    elif key == ord("0"):
                        self.cesto_garrafa = False
                        self.cesto_copo = False
                        self.cesto_celular = False
                        print("[SIMULADOR] Cesto esvaziado!")

                decorrido = time.perf_counter() - t_inicio
                espera = FRAME_INTERVAL - decorrido
                if espera > 0:
                    await asyncio.sleep(espera)
                else:
                    await asyncio.sleep(0.001)
        finally:
            tarefa_rx.cancel()
            if self.cap:
                self.cap.release()
            if self.show_preview:
                try:
                    cv2.destroyAllWindows()
                except cv2.error:
                    pass

    async def executar(self):
        self.inicializar_dispositivo()
        while self.running:
            try:
                print(f"[CAM-NUVEM] Conectando ao servidor Render em {self.server_url}...")
                print("[CAM-NUVEM] (Se o servidor gratuito estiver hibernando, pode levar ~50s para acordar)")
                async with websockets.connect(
                    self.server_url,
                    subprotocols=["arduino"],
                    max_size=10 * 1024 * 1024,
                    open_timeout=120,
                    ping_interval=20,
                    ping_timeout=30,
                ) as ws:
                    print("[CAM-NUVEM] CONECTADO AO SERVIDOR NA NUVEM COM SUCESSO!")
                    await ws.send(json.dumps({
                        "tipo": "DISPOSITIVO_BORDA",
                        "id": "CESTO-NUVEM-AULA",
                        "ack_frames": True,
                    }))
                    await self.loop_captura_e_transmissao(ws)
            except (ConnectionRefusedError, websockets.exceptions.ConnectionClosed):
                if not self.running:
                    break
                print("[CAM-NUVEM] Conexão perdida/indisponível. Reconectando em 2s...")
                await asyncio.sleep(2.0)
            except Exception as e:
                if not self.running:
                    break
                print(f"[CAM-NUVEM] Erro: {e}. Tentando novamente em 3s...")
                await asyncio.sleep(3.0)


def main():
    parser = argparse.ArgumentParser(description="Cliente de Câmera Otimizado para Nuvem (Render) - SmartCart STR")
    parser.add_argument(
        "--url",
        default=DEFAULT_CLOUD_URL,
        help=f"URL do servidor na nuvem (padrão: {DEFAULT_CLOUD_URL})",
    )
    parser.add_argument("--cam", type=int, default=0, help="Índice da Webcam física")
    parser.add_argument("--virtual", action="store_true", help="Forçar Cesto Virtual Sintético")
    parser.add_argument("--no-preview", action="store_true", help="Desativar janela local de preview")
    args = parser.parse_args()

    cliente = CameraCestoNuvemClient(
        server_url=args.url,
        camera_id=args.cam,
        use_virtual=args.virtual,
        show_preview=not args.no_preview,
    )

    try:
        asyncio.run(cliente.executar())
    except KeyboardInterrupt:
        print("\n[CAM-NUVEM] Encerrado pelo usuário.")


if __name__ == "__main__":
    main()
