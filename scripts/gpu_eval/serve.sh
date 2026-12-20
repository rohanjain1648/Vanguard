#!/usr/bin/env bash
# Serve base model + LoRA adapter as an OpenAI-compatible API named "chief-voice".
#   ./serve.sh Qwen/Qwen3-8B /opt/chief/adapter
# Then on your machine: VOICE_EVAL_BASE_URL=http://<vm-ip>:8000/v1 python -m app.voice.eval ...
# (Use an SSH tunnel rather than exposing the port: ssh -L 8000:localhost:8000 ubuntu@<vm-ip>)
set -euo pipefail
BASE_MODEL="${1:-Qwen/Qwen3-8B}"
ADAPTER_DIR="${2:-/opt/chief/adapter}"
exec /opt/voice/bin/vllm serve "$BASE_MODEL" \
  --enable-lora --max-lora-rank 64 \
  --lora-modules chief-voice="$ADAPTER_DIR" \
  --host 127.0.0.1 --port 8000 --max-model-len 8192
