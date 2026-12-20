# Deploying Chief on Nebius AI Cloud

The app is one container (FastAPI + SQLite) behind Caddy, which handles HTTPS.
A small CPU VM is enough. The GPU is only for voice evaluation (see
[scripts/gpu_eval/README.md](../scripts/gpu_eval/README.md)) and is deleted afterwards.

## 1. Create the VM
In the Nebius console go to **Compute → Virtual machines → Create**:
- Preset: the smallest CPU preset (2 vCPU / 8 GB is plenty).
- Image: Ubuntu 24.04.
- Public IP: on. Add your SSH key.
- Boot disk: 30 GB.

Point a DNS A record (for example `chief.example.com`) at the VM's public IP.

## 2. Install Docker
```bash
ssh ubuntu@<vm-ip>
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER && exit   # log back in
```

## 3. Configure and start
```bash
git clone <your-fork-url> chief && cd chief
cp .env.example .env
nano .env    # keys, OWNER_PASSWORD, SESSION_SECRET (long random), DOMAIN,
             # APP_BASE_URL=https://<DOMAIN>, and for the public demo:
             # JUDGE_PASSWORD, SEND_ALLOWLIST
docker compose up -d --build
docker compose logs -f app
```
Caddy gets a certificate for `$DOMAIN` automatically. Open `https://<DOMAIN>`.

## 4. Verify and seed
```bash
docker compose exec app python scripts/smoke_live.py
docker compose exec app python scripts/seed_demo.py     # hosted demo only
```
Then open **Connections** in the dashboard and connect each app.

## 5. Firewall
Allow inbound 22, 80 and 443 only. The app container is not published directly.

## Updating
```bash
git pull && docker compose up -d --build
```
Data lives in the `chief-data` volume and survives rebuilds. To back it up:
`docker compose exec app python -c "import sqlite3; sqlite3.connect('/app/data/app.db').backup(sqlite3.connect('/app/data/backup.db'))"`.

## Costs
Keep the CPU VM small, and delete the evaluation GPU as soon as the report is
written. Token Factory and Tavily usage show in the dashboard header (hover it).
The Tavily daily cap is `TAVILY_DAILY_CREDIT_CAP`.
