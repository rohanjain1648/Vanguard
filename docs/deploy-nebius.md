# Deploying Chief on Nebius AI Cloud

Chief runs as one container (FastAPI + SQLite) behind Caddy, which handles HTTPS. A small CPU VM is enough. A GPU is needed only for evaluating the fine-tuned voice model ([scripts/gpu_eval/README.md](../scripts/gpu_eval/README.md)), and you delete it afterwards.

Console labels below match the Nebius docs as of December 2026. Where the docs say nothing (for example default firewall rules), this guide says so.

## Before you start

- **Keys:** a Nebius Token Factory API key, a Composio API key and a Tavily API key, plus Nebius AI Cloud access.
- **Test accounts for a public demo.** Don't use real mailboxes:
  - **founder:** the Gmail account Chief reads.
  - **demo sender:** a second Gmail account that emails the founder during seeding.
  - **judge inbox:** the only address judges can "Send now" to.
- **A hostname for HTTPS.** Use your own domain, or `<vm-ip>.sslip.io`, which needs no DNS setup and works with Caddy's automatic certificates.

## 1. Create an SSH key (on your laptop)

```bash
ssh-keygen -t ed25519 -f ~/.ssh/nebius_chief -C chief-vm
cat ~/.ssh/nebius_chief.pub      # paste this into the console
```

## 2. Create the VM (Nebius console)

1. Go to **Compute → Virtual machines → Create resource → Virtual machine**.
2. **Compute step:**
   - Select **Without GPUs** (CPU-only VMs are always Regular).
   - Region: for example `eu-north1`.
   - Platform: `cpu-d3` (AMD Epyc Genoa), preset `2vcpu-8gb`, which is the smallest.
   - Name the VM `chief`.
3. **Storage step:**
   - Click the **Boot disk** card, then **New VM-managed disk**.
   - Image: Ubuntu 24.04. Choose the image without CUDA if one is offered; this VM needs no GPU drivers.
   - Size: 30 GiB.
4. **Network step:**
   - Use the default network and subnet.
   - Set **Public IP address** to **static**. A dynamic address goes back to the pool if the VM stays stopped for more than an hour. That breaks DNS and the hosted demo.
5. **Configuration step:**
   - Under **Username and SSH key**, click **Create**.
   - Enter a username, for example `chief`. Don't use `root` or `admin`.
   - Paste the public key and click **Add credentials**.
6. Review, then click **Create VM**. Note the public IP address.

> **Firewall:** the Nebius docs don't describe default inbound rules. Step 4 opens ports 22, 80 and 443 on the VM. If HTTPS still can't connect, check your project's network settings in the console.

## 3. Point the hostname at the VM

Add an **A record** (for example `chief.example.com` → the VM's IP address). Or use `203.0.113.7.sslip.io`, replacing the example numbers with your VM's IP address. Wait until `ping <hostname>` returns your VM's IP address.

## 4. Prepare the VM

```bash
ssh -i ~/.ssh/nebius_chief chief@<vm-ip>

sudo apt-get update && sudo apt-get -y upgrade
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER
sudo ufw allow OpenSSH && sudo ufw allow 80/tcp && sudo ufw allow 443/tcp && sudo ufw --force enable
exit                                   # log back in so the docker group applies
ssh -i ~/.ssh/nebius_chief chief@<vm-ip>
```

## 5. Get the code and configure it

```bash
git clone https://github.com/rohanjain1648/Vanguard.git chief && cd chief
cp .env.example .env
python3 -c "import secrets; print(secrets.token_urlsafe(48))"   # use as SESSION_SECRET
nano .env
chmod 600 .env
```

| Setting | Value |
|---|---|
| `NEBIUS_API_KEY`, `COMPOSIO_API_KEY`, `TAVILY_API_KEY` | your keys |
| `NEBIUS_REASONER_MODEL` | keep the default at first; the smoke test in step 6 lists close matches if the ID is wrong |
| `SESSION_SECRET` | the generated string (Chief won't start with a weak one) |
| `OWNER_PASSWORD` | a strong password for the founder |
| `JUDGE_PASSWORD` | a separate demo password; leave it empty to turn off judge mode |
| `SEND_ALLOWLIST` | the judge-inbox address(es) |
| `FOUNDER_EMAIL` | the founder Gmail address |
| `DEMO_SENDER_USER_ID` | keep `demo-sender` |
| `GITHUB_WATCH_REPOS` | a test repository, for example `you/your-app` |
| `DEMO_LINEAR_TEAM_ID` | the Linear team used by the seeded invoice proposal |
| `DOMAIN` | your hostname from step 3 |
| `APP_BASE_URL` | `https://` followed by your `DOMAIN` |
| `ENABLE_SCHEDULER` | `1` |
| `CHIEF_FAKE_SERVICES` | `0` |

## 6. Start Chief and check it

```bash
docker compose up -d --build
docker compose logs -f app              # Ctrl+C after "Application startup complete"
curl -s https://<DOMAIN>/health         # → {"status":"ok"}
docker compose exec app python scripts/smoke_live.py
docker compose exec app python scripts/verify_composio.py
```

- The Composio checks in `smoke_live.py` fail until Gmail is connected (step 7). Everything else should PASS.
- If the model ID is wrong, put the suggested ID in `.env` and run `docker compose up -d` again.
- `verify_composio.py` warns if a tool name or argument in `app/integrations/catalog.py` doesn't match the live Composio catalogue.

## 7. Connect the apps

1. Open `https://<DOMAIN>` and sign in with the owner password.
2. Open **Connections** and connect Gmail, Google Calendar, Slack, GitHub and Linear. For a public demo, use the founder test accounts.
3. Run `smoke_live.py` again. All checks should PASS.

## 8. Seed the demo (public demo only)

1. In the Composio dashboard, connect the demo-sender Gmail account under the user ID `demo-sender`.
2. Run:
   ```bash
   docker compose exec app python scripts/seed_demo.py
   ```
   This sends three fictional emails to the founder inbox, creates a calendar invite, and restores the demo proposals and watchlist.
3. If the script reports that an attachment upload failed, attach the files by hand. Copy them out of the container with this command, then forward them to the founder inbox:
   ```bash
   docker compose cp app:/app/data/demo_assets ./
   ```

## 9. Voice data and evaluation

Export your sent mail with Google Takeout (an `.mbox` file). From your laptop:

```bash
scp -i ~/.ssh/nebius_chief Sent.mbox chief@<vm-ip>:~/chief/
```

On the VM:

```bash
docker compose cp Sent.mbox app:/app/data/Sent.mbox && rm Sent.mbox
docker compose exec app python scripts/import_voice.py --mbox data/Sent.mbox --owner <your-address>
docker compose exec app rm /app/data/Sent.mbox
docker compose exec app python scripts/build_enron_dataset.py      # public benchmark, ~420 MB once
```

Then go to the **Voice** tab:

- Click **Rebuild style card**.
- Click **Run evaluation** for your dataset and one Enron dataset.
- Click **Start fine-tune on Token Factory** once your dataset has 150+ replies.

The Voice tab and API show counts and scores only, never your messages. Your mail is sent only to Nebius, for inference, training and scoring.

## 10. Check judge mode

In a private browser window, sign in with the judge password and confirm:

- The demo banner is shown.
- "Send now" to an address outside `SEND_ALLOWLIST` is saved as a draft instead.
- There are no Run, Fine-tune or Connect controls.

The demo restores itself every night at 03:00 UTC.

## Running it

- **Update:**
  ```bash
  cd ~/chief && git pull && docker compose up -d --build
  ```
- **Back up:** data lives in the `chief-data` Docker volume and survives rebuilds. To take a copy:
  ```bash
  docker compose exec app python -c "import sqlite3; sqlite3.connect('/app/data/app.db').backup(sqlite3.connect('/app/data/backup.db'))"
  ```
- **Costs:** hover over the dashboard header to see Token Factory calls, tokens and Tavily credits used today. `TAVILY_DAILY_CREDIT_CAP` sets the Tavily limit.
- **Static IP:** deleting the VM releases its static IP. Stopping it keeps the IP, but the site is down while it's stopped.
- **GPU VM:** delete the evaluation GPU VM as soon as the report is written.
