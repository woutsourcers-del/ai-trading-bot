#!/bin/bash
# Deploy the 4-Agent AI Trading Bot on the Oracle Always Free VPS.
# PAPER TRADING ONLY — no live trading, no real money, no MT5.
# Run ON THE VPS as user ubuntu, from /home/ubuntu/ai-trading-bot:
#   bash deploy.sh
# It does NOT touch Hermes, does NOT open firewall ports, and does NOT
# start a 24/7 loop process — a systemd timer runs one scan every 15 min.
set -euo pipefail
cd "$(dirname "$0")"

echo "== 1. Paper-only guard =="
grep -q "^paper_trading: true" config.yaml || { echo "ABORT: paper_trading is not true in config.yaml"; exit 1; }
grep -q "risk_per_trade_pct: 1.0" config.yaml || echo "WARNING: risk_per_trade_pct is not 1.0 — check config.yaml"
echo "OK: paper_trading=true"

echo "== 2. Python venv + deps =="
command -v python3 >/dev/null || { echo "ABORT: python3 not found — run: sudo apt update && sudo apt install -y python3 python3-venv python3-pip"; exit 1; }
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt
echo "OK: deps installed"

echo "== 3. Test one paper scan (fresh 10000 USD paper state) =="
rm -rf data
.venv/bin/python main.py --once
echo "--- paper state after test run ---"
cat data/paper_state.json

echo "== 4. Install systemd service + timer (needs sudo, ubuntu user) =="
sudo cp ai-trading-bot.service /etc/systemd/system/ai-trading-bot.service
sudo cp ai-trading-bot.timer /etc/systemd/system/ai-trading-bot.timer
sudo systemctl daemon-reload
sudo systemctl enable --now ai-trading-bot.timer
echo "--- timer status ---"
systemctl status ai-trading-bot.timer --no-pager || true
systemctl list-timers ai-trading-bot.timer --no-pager || true

echo "== 5. Hermes must be untouched =="
systemctl is-active hermes-gateway.service || echo "NOTE: hermes-gateway.service is not active — it was NOT touched by this script. Check it separately if you expect it running."

echo "== 6. Dashboard stays localhost-only =="
echo "Dashboard is NOT started by the timer (it binds 127.0.0.1:8765 only)."
echo "To view it on the VPS, SSH in with port forwarding, then open http://127.0.0.1:8765 in your browser:"
echo "  ssh -i <your-key> -L 8765:127.0.0.1:8765 ubuntu@<YOUR_VPS_IP>"
echo "Do NOT open port 8765 in the Oracle firewall / iptables."

echo ""
echo "DONE. Paper bot will now scan every 15 min (:00, :15, :30, :45)."
echo "Check logs any time with: journalctl -u ai-trading-bot --no-pager -n 50"
echo "Paper state: /home/ubuntu/ai-trading-bot/data/paper_state.json"
