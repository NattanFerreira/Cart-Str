#!/usr/bin/env bash
set -o errexit

pip install --upgrade pip
# 1. Instala exclusivamente a variante CPU do PyTorch (~180 MB em vez de ~2.5 GB CUDA)
pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu
# 2. Instala demais dependências do servidor STR
pip install --no-cache-dir -r requirements.txt
# 3. Garante opencv-python-headless (sem dependência de libGL.so.1 em container Linux)
pip uninstall -y opencv-python opencv-python-headless || true
pip install --no-cache-dir "opencv-python-headless>=4.8.0"
