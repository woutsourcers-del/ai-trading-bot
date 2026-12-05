"""
News Analyst Agent — video blueprint sources, all free, no key.

- ForexFactory calendar: high AND medium impact (video), not just high.
- FRED US 2yr (DGS2) / 10yr (DGS10) yields — free CSV, no key.
- Headline feeds: GDELT doc API, Fed press RSS, ECB press RSS, EIA (best-effort).
Output per instrument: BULLISH / BEARISH / NEUTRAL + reason.
Graceful fallback everywhere: a dead feed logs a warning and is
recorded as degraded — it never kills a scan.
"""
import logging
from datetime import datetime, timedelta, timezone
from xml.etree import ElementTree as ET

import requests

log = logging.getLogger(__name__)


def _get(url, timeout=10, headers=None):
    return requests.get(url, timeout=timeout,
                        headers=headers or {"User-Agent": "ai-trading-bot-demo/1.0"})


def _fred_yield(url):
    try:
        r = _get(url)
        r.raise_for_status()
        lines = [l for l in r.text.strip().splitlines()[1:] if "," in l and not l.endswith(",.")]
        # last non-empty value
        for line in reversed(lines):
            d, v = line.split(",", 1)
            if v.strip() not in ("", "."):
                return float(v), d
    except Exception as exc:  # noqa: BLE001
        log.warning("FRED fetch failed (%s): %s", url, exc)
    return None, None


def _headlines():
    """Best-effort headline scan. Returns list of (source, title)."""
    out = []
    feeds = [
        ("Fed", "https://www.federalreserve.gov/feeds/press_all.xml"),
        ("ECB", "https://www.ecb.europa.eu/rss/press.xml"),
    ]
    for source, url in feeds:
        try:
            r = _get(url, timeout=10)
            root = ET.fromstring(r.content)
            for item in list(root.iter("item"))[:5]:
                title = item.findtext("title") or ""
                if title:
                    out.append((source, title.strip()))
        except Exception as exc:  # noqa: BLE001
            log.warning("Headline feed %s failed: %s", source, exc)
    # GDELT: top docs mentioning central banks / rates in last day
    try:
        r = _get("https://api.gdeltproject.org/api/v2/doc/doc?query=(Federal%20Reserve%20OR%20ECB%20OR%20interest%20rate)&mode=ArtList&maxrecords=5&format=json", timeout=10)
        if r.ok:
            for a in r.json().get("articles", [])[:5]:
                out.append(("GDELT", a.get("title", "")))
    except Exception as exc:  # noqa: BLE001
        log.warning("GDELT fetch failed: %s", exc)
    return out


def check_news_block(cfg, now=None):
    """Legacy single-flag check used by main.py's guard. High OR medium impact."""
    now = now or datetime.now(timezone.utc)
    ncfg = cfg["news"]
    horizon = now + timedelta(hours=ncfg.get("block_hours_ahead", 2))
    wanted = set(ncfg.get("currencies", []))
    try:
        resp = _get(ncfg["calendar_url"], timeout=ncfg.get("timeout_seconds", 10))
        resp.raise_for_status()
        root = ET.fromstring(resp.content)
    except Exception as exc:  # noqa: BLE001
        log.warning("News feed unavailable (%s) — proceeding WITHOUT a news block", exc)
        return {"blocked": False, "events": [], "reason": f"News feed unavailable ({exc}) — check degraded, not blocking.", "source": ncfg["calendar_url"]}
    events = []
    for ev in root.findall("event"):
        try:
            impact = (ev.findtext("impact") or "").strip()
            currency = (ev.findtext("country") or "").strip()
            title = (ev.findtext("title") or "").strip()
            date_s, time_s = (ev.findtext("date") or "").strip(), (ev.findtext("time") or "").strip()
            if impact not in ("High", "Medium") or currency not in wanted:
                continue
            dt = None
            for fmt in ("%m-%d-%Y %I:%M%p", "%m-%d-%Y %H:%M"):
                try:
                    dt = datetime.strptime(f"{date_s} {time_s}", fmt); break
                except ValueError:
                    continue
            if dt is None:
                continue
            dt = dt.replace(tzinfo=timezone.utc)
            if now <= dt <= horizon:
                events.append({"time": dt.isoformat(), "currency": currency, "title": title, "impact": impact})
        except Exception:  # noqa: BLE001
            continue
    return {"blocked": bool(events), "events": events,
            "reason": (f"{len(events)} high/medium event(s) within 2h: " + "; ".join(f"{e['currency']} {e['title']}" for e in events)) if events else "No high/medium events in the next 2 hours.",
            "source": ncfg["calendar_url"]}


def analyse_news(cfg, instruments):
    """Per-instrument BULLISH/BEARISH/NEUTRAL + yields + headlines."""
    block = check_news_block(cfg)
    y2, d2 = _fred_yield(cfg["news"]["fred_2y_url"])
    y10, d10 = _fred_yield(cfg["news"]["fred_10y_url"])
    spread = round(y10 - y2, 2) if (y10 is not None and y2 is not None) else None
    headlines = _headlines()
    # Yield read: rising 2y / inverted curve (10y-2y < 0) is USD-supportive in the video's logic
    usd_bias = "NEUTRAL"
    if spread is not None:
        usd_bias = "BULLISH" if spread < 0 else ("BEARISH" if spread > 0.5 else "NEUTRAL")
    per_inst = {}
    for inst in instruments:
        cur = inst["currency"]
        if block["blocked"] and any(e["currency"] == cur or e["currency"] == "USD" for e in block["events"]):
            bias, reason = "NEUTRAL", f"News block: {block['reason']}"
        elif cur == "USD":
            bias, reason = usd_bias, f"US 2y {y2}% / 10y {y10}% (spread {spread}pp) on {d10 or d2}."
        else:
            bias, reason = "NEUTRAL", "No instrument-specific high/medium event in the next 2h."
        per_inst[inst["name"]] = {"bias": bias, "reason": reason}
    return {"blocked": block["blocked"], "events": block["events"], "reason": block["reason"],
            "yields": {"us_2y": y2, "us_10y": y10, "spread_10y_2y": spread, "usd_bias": usd_bias},
            "headlines": headlines, "per_instrument": per_inst}
