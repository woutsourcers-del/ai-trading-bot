"""
Optional AI calls — video: DeepSeek Flash (cheapest, $2 min recharge)
or Grok free model as alternative.

With NO key set (the default), all three agent calls use the
rule-based fallback and API cost is $0.00 — the bot and the backtest
run fully offline. With a key, the same prompts are sent to the LLM
and its JSON answer is used; any parse failure falls back to rules.

Env (in .env, never commit):
  AI_PROVIDER=deepseek|grok|none
  DEEPSEEK_API_KEY=...
  GROK_API_KEY=...        (xAI; also accepts XAI_API_KEY)
"""
import json
import logging
import os

import requests

log = logging.getLogger(__name__)
# Rough public pricing used only for cost display (not a bill):
# DeepSeek Chat ~$0.14/1M input, $0.28/1M output tokens — tiny per scan.
_COST_PER_1K_TOKENS_USD = 0.0002


class AIClient:
    def __init__(self, cfg):
        self.cfg = cfg
        self.provider = (os.getenv("AI_PROVIDER") or cfg.get("ai", {}).get("provider", "none")).lower()
        self.key = ""
        self.model = ""
        self.url = ""
        if self.provider == "deepseek":
            self.key = os.getenv("DEEPSEEK_API_KEY", "")
            self.model = cfg["ai"]["model_deepseek"]
            self.url = "https://api.deepseek.com/chat/completions"
        elif self.provider == "grok":
            self.key = os.getenv("GROK_API_KEY") or os.getenv("XAI_API_KEY", "")
            self.model = cfg["ai"]["model_grok"]
            self.url = "https://api.x.ai/v1/chat/completions"
        self.calls = 0
        self.api_cost_usd = 0.0
        if self.provider != "none" and not self.key:
            log.warning("AI_PROVIDER=%s but no API key in .env — using rule-based fallback ($0.00)", self.provider)
            self.provider = "none"

    @property
    def active(self):
        return self.provider != "none" and bool(self.key)

    def ask(self, system_prompt, user_prompt):
        """One LLM call. Returns dict or None (caller falls back to rules)."""
        if not self.active:
            return None
        self.calls += 1
        try:
            r = requests.post(self.url, headers={
                "Authorization": f"Bearer {self.key}", "Content-Type": "application/json",
            }, json={"model": self.model, "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ], "temperature": 0.2, "response_format": {"type": "json_object"}}, timeout=60)
            r.raise_for_status()
            usage = r.json().get("usage", {})
            total_tokens = usage.get("total_tokens", 1000)
            self.api_cost_usd += total_tokens / 1000 * _COST_PER_1K_TOKENS_USD
            content = r.json()["choices"][0]["message"]["content"]
            return json.loads(content)
        except Exception as exc:  # noqa: BLE001
            log.warning("AI call failed (%s) — falling back to rules", exc)
            return None
