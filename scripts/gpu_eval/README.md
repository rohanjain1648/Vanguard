# Evaluating the fine-tuned voice model on a Nebius AI Cloud GPU

Use this when the fine-tuned model can't be served on Token Factory (custom-weights
serving there is in beta, by request). The GPU runs only while you evaluate or record
the demo. **Delete it afterwards.**

1. **Make the training file** (train split only, style card as system prompt):
   ```bash
   python -c "from app.db import init_db; init_db(); from app.voice.finetune import export_jsonl; print(export_jsonl('rohan','data/train.jsonl'))"
   ```
2. **Create a preemptible GPU VM** in the Nebius console (Compute → Virtual machines →
   Create; choose a 1×H100/L40S *preemptible* preset and Ubuntu with CUDA). Paste
   `cloud-init.yaml` as user data. The `nebius` CLI works too: see
   `nebius compute instance create --help`.
3. **Get an adapter**, either:
   - download the Token Factory job's checkpoint (`GET /v1/fine_tuning/jobs/{id}/checkpoints`)
     to `/opt/chief/adapter`, or
   - train it there: `scp data/train.jsonl scripts/gpu_eval/train_lora.py ubuntu@VM:/opt/chief/` then
     `/opt/voice/bin/python /opt/chief/train_lora.py --data /opt/chief/train.jsonl`.
4. **Serve it**: `scp scripts/gpu_eval/serve.sh ubuntu@VM:/opt/chief/ && ssh ubuntu@VM /opt/chief/serve.sh`
5. **Tunnel and evaluate** from your machine:
   ```bash
   ssh -N -L 8000:localhost:8000 ubuntu@VM &
   VOICE_EVAL_BASE_URL=http://localhost:8000/v1 python -m app.voice.eval \
       --dataset rohan --dataset enron:mann-k --candidates baseline,style_card,finetuned \
       --report docs/voice-eval-report.md --promote
   ```
6. **Delete the VM** in the console.
