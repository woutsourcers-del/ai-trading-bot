> **Note for this repo:** this is the original 26 Nov 2026 deploy note, kept as a historical record. It refers to `ai-trading-bot-paper.tar.gz`, a one-off packaging artifact that is **not** included in this repo — use the files in this repo directly instead (see `README.md` → Deploying to a VPS).

# VPS deploy — 4-Agent AI Trading Bot (PAPER ONLY)

**Approved:** backtest reviewed and approved by the user on 26 Nov 2026.
**Paper only. No live trading, no real money, no MT5.**
**VPS:** Oracle Always Free, `always-free-vps`, Ubuntu 24.04, 1 OCPU / 1 GB RAM,
public IP `<YOUR_VPS_IP>`, SSH user `ubuntu`.

**Why manual steps are needed:** SSH from Muse's VM to the VPS is blocked —
`ssh ubuntu@<YOUR_VPS_IP>` fails with `Connection reset by 198.19.0.1 port 3128`
(the egress proxy blocks outbound port 22; same as on 22 Nov 2026). So the bot
could not be copied or started from here. Everything below is ready to run
from the user's own laptop instead.

## What is in this folder

| File | What it is |
|---|---|
| `ai-trading-bot-paper.tar.gz` | The bot code, fresh paper state (no old trades). Excludes `.venv`, `__pycache__`, `data/` |
| `deploy.sh` | Run on the VPS — creates venv, installs deps, runs one test scan, installs + enables the timer |
| `ai-trading-bot.service` | systemd oneshot service: one paper scan per run |
| `ai-trading-bot.timer` | systemd timer: every 15 min (`:00, :15, :30, :45`) |
| `VPS_DEPLOY.md` | This file |

The tarball also contains copies of `deploy.sh`, the `.service` and `.timer`
files, so you only need to copy the tarball to the VPS.

## Step 1 — Copy the package to the VPS (from your laptop)

Your SSH private key is the `.key` file Oracle gave you when the instance was created. Copy that key file to your laptop first if
you do not already have it there, and keep it private.

From your laptop, in the folder containing the tarball and the key:

```bash
chmod 600 <your-ssh-key>
scp -i <your-ssh-key> ai-trading-bot-paper.tar.gz ubuntu@<YOUR_VPS_IP>:/home/ubuntu/
```

## Step 2 — On the VPS: unpack and run deploy.sh

```bash
ssh -i <your-ssh-key> ubuntu@<YOUR_VPS_IP>
cd /home/ubuntu
tar -xzf ai-trading-bot-paper.tar.gz
cd ai-trading-bot
bash deploy.sh
```

`deploy.sh` will:
1. Refuse to run if `paper_trading: true` is not set in `config.yaml`.
2. Create `.venv` and `pip install -r requirements.txt` (lightweight: pandas,
   numpy, yfinance, requests, pyyaml, python-dotenv — fits the 1 GB VPS).
3. Run one test paper scan (`python main.py --once`) from a **fresh $10,000
   paper balance** — it does NOT carry over the 2 paper trades opened during
   local testing on 26 Nov 2026.
4. Install the service + timer with sudo, enable the timer.
5. Check that `hermes-gateway.service` was not touched (it only reports its
   status; it does not stop, restart or change Hermes).

## Step 3 — Verify it is running

On the VPS:

```bash
systemctl status ai-trading-bot.timer --no-pager
systemctl list-timers ai-trading-bot.timer --no-pager
journalctl -u ai-trading-bot --no-pager -n 50
cat /home/ubuntu/ai-trading-bot/data/paper_state.json
```

You should see the timer `active (waiting)`, next trigger at the next
quarter-hour, and after the first timed run, a paper balance of $10,000
(or slightly changed if a paper trade opened/closed) in `paper_state.json`.

Logs for each scan are in the journal; the bot also writes
`data/paper_state.json` and `data/trades.csv` after every scan.

## What the timer does (and does not do)

- **Does:** one paper scan every 15 minutes, serial, no overlap. News check,
  technical scan (RSI/EMA), risk check (1% risk/trade, min 1.5:1 reward-to-risk),
  paper execution only.
- **Does not:** run a 24/7 loop process, trade live, touch MT5, move real
  money, open any firewall port, or touch Hermes.
- **Dashboard:** not started by the timer. It binds `127.0.0.1:8765` only.
  To view it, SSH with port forwarding from your laptop, then open
  `http://127.0.0.1:8765` in your browser:
  ```bash
  ssh -i <your-ssh-key> -L 8765:127.0.0.1:8765 ubuntu@<YOUR_VPS_IP>
  ```
  On the VPS, start it separately if you want it:
  ```bash
  cd /home/ubuntu/ai-trading-bot && .venv/bin/python main.py --loop --dashboard
  ```
  Do **not** open port 8765 in the Oracle Cloud firewall or iptables.

## Telegram alerts — disabled by default, how to enable later

Telegram is **off** by default. Without it, trade alerts are logged to the
console/journal only. No token has been set anywhere, and none is needed to
run the paper bot.

To enable it later, you need to provide two values (the bot cannot invent
them — they belong to your Telegram account):

1. **Bot token:** in Telegram, message the verified **@BotFather**, send
   `/newbot`, give it a display name and a username ending in `bot`, and copy
   the HTTP API token it returns.
2. **Chat ID:** message **@userinfobot**, send `/start`, and copy your chat ID.

Then, on the VPS:

```bash
cd /home/ubuntu/ai-trading-bot
cp .env.example .env   # if .env does not exist yet
nano .env
# set: TELEGRAM_BOT_TOKEN=<token from BotFather>
#      TELEGRAM_CHAT_ID=<your chat ID>
# leave AI_PROVIDER=none unless you want DeepSeek/Grok (see README)
```

Then restart the timer so the next scan picks it up (no need to reboot):

```bash
sudo systemctl restart ai-trading-bot.timer
journalctl -u ai-trading-bot --no-pager -n 20
```

Only that chat ID receives alerts. Test with one paper scan and check your
Telegram — if no alert arrives, the alert is recorded in the journal, not
silently dropped.

## If something goes wrong

- **Timer not firing:** `systemctl status ai-trading-bot.timer`, then
  `sudo systemctl daemon-reload && sudo systemctl enable --now ai-trading-bot.timer`.
- **A scan fails:** `journalctl -u ai-trading-bot --no-pager -n 100` — paste
  the last lines back to Muse.
- **Disk / memory:** the bot is ~2 MB + a small venv. Check with
  `df -h /` and `free -h`. If the VPS is tight because of Hermes, do not
  delete anything under `/home/ubuntu/.hermes/` — ask first.
- **Stop the paper bot any time:** `sudo systemctl disable --now ai-trading-bot.timer`
  (this stops future scans; it does not delete any paper trades or files).
- **Never** set `paper_trading: false` in `config.yaml` — the code refuses
  live mode, and there is no live implementation in this codebase.
