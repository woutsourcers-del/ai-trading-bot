> **Note for this repo:** this is the original 27 Nov 2026 dashboard-update note, kept as a historical record. It refers to `ai-trading-bot-dashboard-v2.tar.gz`, a one-off packaging artifact that is **not** included in this repo — `dashboard.py` in this repo already contains the v2 changes.

# Dashboard v2 update — paper trading bot (VPS)

**What this fixes:** the old dashboard left the P&L column blank for open
trades and did not show SL/TP, so there was no way to tell if an open
trade was in profit or loss. Dashboard v2 shows, for each open trade:
live current price, SL, TP, size, **unrealised (floating) P&L in $ and
%** (green = profit, red = loss), distance left to TP and to SL, plus
total unrealised P&L and **Equity = Balance + floating P&L** at the top.
Closed trades are unchanged (realised P&L). `/api/status` carries the
same new fields per open trade.

**What it does NOT change:** no trading logic, no `config.yaml`, no risk
settings, no SL/TP, no `paper_state.json`. **No trailing stop was added**
— exits are still the fixed SL/TP set at entry. Unrealised P&L is
display-only; it only becomes realised when a trade closes at SL/TP.
Live prices come from the Yahoo chart API (same endpoint as
`agents/data_feed.py`), cached for 60 seconds; if Yahoo is unreachable
the page still loads and shows "—" for price/P&L.

**Package:** `ai-trading-bot-dashboard-v2.tar.gz` — contains ONLY
`dashboard.py` at the top level, so extracting it over the existing
install replaces just that one file. Nothing else is in the tarball.

## How to update on the VPS

The timer scans keep running independently — stopping the dashboard
does **NOT** stop the 15-minute paper scans. Only the web page goes
down for a few seconds while you restart it.

**1. Get the tarball onto the VPS.** Either download it from the link
Muse gives you, or copy it from your Mac (from the folder containing
the tarball and your SSH key):
```bash
scp -i <your-ssh-key> ai-trading-bot-dashboard-v2.tar.gz ubuntu@<YOUR_VPS_IP>:/home/ubuntu/ai-trading-bot/
```

**2. SSH into the VPS** (from your Mac):
```bash
cd ~/Downloads
ssh -i <your-ssh-key> ubuntu@<YOUR_VPS_IP>
```

**3. On the VPS, stop the old dashboard, replace the file, restart it:**
```bash
cd /home/ubuntu/ai-trading-bot
pkill -f "main.py --dashboard"
sleep 2
tar -xzf ai-trading-bot-dashboard-v2.tar.gz
nohup .venv/bin/python main.py --dashboard > dashboard.log 2>&1 &
sleep 3
curl -s http://127.0.0.1:8765/api/status | grep -E "total_unrealised_pnl|equity|current_price"
```

You should see `total_unrealised_pnl`, `equity`, and `current_price`
values (real numbers, not blank). If `curl` returns nothing, check
`tail -20 dashboard.log` and make sure no old dashboard is still
holding port 8765 (`ss -tlnp | grep 8765`).

**4. View it in your browser.** On your Mac, in a *new* Terminal window
(not the VPS window), start the tunnel and leave that window open:
```bash
cd ~/Downloads
ssh -i <your-ssh-key> -L 8765:127.0.0.1:8765 ubuntu@<YOUR_VPS_IP>
```
Then open http://127.0.0.1:8765 — the Open Trades table now has
Current, SL, TP, Size, Unrealised P&L, Dist to TP, Dist to SL columns.

## If something goes wrong

- Page shows "—" for price/P&L: Yahoo was unreachable at that moment.
  The page still works; refresh to retry. SL/TP are still shown.
- "Address already in use": an old dashboard is still running.
  Run `pkill -f "main.py --dashboard"` again, wait, then restart.
- "This site can't be reached" in the browser: the SSH tunnel window on
  your Mac is not connected — check it shows `ubuntu@always-free-vps:~$`
  and leave it open while viewing.
- To go back to the old dashboard, re-extract the original file from
  `ai-trading-bot-paper.tar.gz` (`tar -xzf ai-trading-bot-paper.tar.gz
  dashboard.py`) and restart the same way.
