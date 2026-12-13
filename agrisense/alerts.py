"""Alerts: Telegram bot + n8n webhook, with cooldowns so nobody gets spammed.

The bot token never goes in the code. Either paste it on the dashboard
(Live field > Alerts > Get alerts on Telegram; it is saved in data/telegram.json
on this computer only) or set environment variables:

    TELEGRAM_BOT_TOKEN   token from @BotFather            (optional, wins over the dashboard)
    TELEGRAM_CHAT_ID     your chat id                     (optional - or just send /start to the bot)
    N8N_WEBHOOK_URL      n8n "Webhook" node production URL (optional; or paste it on the dashboard)

n8n route: docs/n8n_agrisense_alerts.json is a ready workflow (Webhook -> Telegram).
Each alert is POSTed as JSON {ts, kind, level, title, message, text}; "text" is ready to send.

Telegram commands understood by the bot:
    /start   subscribe this chat to alerts
    /status  current field readings and advice
    /stop    unsubscribe
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime

from . import ROOT, warehouse

CHATS_FILE = ROOT / "data" / "telegram_chats.json"
CONFIG_FILE = ROOT / "data" / "telegram.json"      # token pasted on the dashboard (this computer only)
N8N_FILE = ROOT / "data" / "n8n.json"               # n8n webhook URL pasted on the dashboard
N8N_WORKFLOW = ROOT / "docs" / "n8n_agrisense_alerts.json"
API = os.environ.get("TELEGRAM_API_BASE", "https://api.telegram.org")

# minimum seconds between two alerts of the same kind+title
COOLDOWN = {"irrigation": 600, "disease": 900, "anomaly": 120, "device": 120, "test": 0}
ICON = {"critical": "🔴", "warning": "🟠", "info": "🟢"}


def _post(url: str, payload: dict, timeout=10) -> None:
    """POST JSON and ignore the reply (an n8n webhook answers with text or JSON)."""
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        r.read()


def alert_text(alert: dict) -> str:
    return f"{ICON.get(alert['level'], '•')} {alert['title']}\n{alert['message']}\n{alert['ts']}"


def _post_json(url: str, payload: dict, timeout=8):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode() or "{}")


class Notifier:
    def __init__(self, status_text=None, on_alert=None):
        self.token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        self.token_source = "env" if self.token else None
        self.bot = None                                 # the bot's @username, from Telegram's getMe
        if not self.token:
            try:
                cfg = json.loads(CONFIG_FILE.read_text())
                self.token, self.bot = cfg.get("token", "").strip(), cfg.get("bot")
                self.token_source = "dashboard" if self.token else None
            except Exception:
                pass
        self._poll_gen = 0
        self.n8n = os.environ.get("N8N_WEBHOOK_URL", "").strip()
        self.n8n_source = "env" if self.n8n else None
        if not self.n8n:
            try:
                self.n8n = json.loads(N8N_FILE.read_text()).get("url", "").strip()
                self.n8n_source = "dashboard" if self.n8n else None
            except Exception:
                pass
        self.status_text = status_text or (lambda: "No data yet.")
        self.on_alert = on_alert or (lambda a: None)
        self.chats: set[int] = set()
        env_chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
        if env_chat.lstrip("-").isdigit():
            self.chats.add(int(env_chat))
        try:
            self.chats.update(int(c) for c in json.loads(CHATS_FILE.read_text()))
        except Exception:
            pass
        self.last_sent: dict[str, float] = {}
        self.telegram_error = None
        self.n8n_error = None
        self.lock = threading.Lock()

    # ---------------------------------------------------------------- status
    def channel_status(self) -> dict:
        return dict(telegram=bool(self.token), telegram_chats=len(self.chats), telegram_error=self.telegram_error,
                    telegram_bot=self.bot, telegram_source=self.token_source,
                    n8n=bool(self.n8n), n8n_error=self.n8n_error, n8n_source=self.n8n_source,
                    n8n_url=self.n8n.split("://", 1)[-1] if self.n8n else None)

    # ---------------------------------------------------------------- n8n from the dashboard
    def connect_n8n(self, url: str) -> dict:
        url = (url or "").strip()
        if self.n8n_source == "env":
            raise ValueError("The n8n URL is already set by N8N_WEBHOOK_URL in IntelliJ's run settings.")
        if not re.match(r"^https?://[^\s/]+/\S+$", url):
            raise ValueError("Paste the full webhook URL, like http://localhost:5678/webhook/agrisense-alert")
        if "/webhook-test/" in url:
            raise ValueError("That is n8n's Test URL, which only works while the editor is listening. Switch the "
                             "workflow to Active and copy the Production URL (it has /webhook/, not /webhook-test/).")
        hello = dict(ts=datetime.now().strftime("%Y-%m-%d %H:%M:%S"), kind="test", level="info",
                     title="AgriSense connected", message="Field alerts will arrive here through n8n.")
        hello["text"] = alert_text(hello)
        try:
            _post(url, hello)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise ValueError("n8n says this webhook is not registered. Open the AgriSense workflow in n8n, "
                                 "switch it to Active (top right) and copy the Production URL again.")
            raise ValueError(f"n8n answered HTTP {e.code}. Check that the Webhook node's method is POST.")
        except Exception as e:
            raise ValueError("Can't reach n8n at that address. Is n8n running? Start it with  n8n start  "
                             f"and open http://localhost:5678 ({type(e).__name__}).")
        with self.lock:
            self.n8n, self.n8n_source, self.n8n_error = url, "dashboard", None
            N8N_FILE.write_text(json.dumps({"url": url}))
        return self.channel_status()

    def disconnect_n8n(self) -> dict:
        if self.n8n_source == "env":
            raise ValueError("This URL comes from N8N_WEBHOOK_URL in IntelliJ's run settings; remove it there.")
        with self.lock:
            self.n8n, self.n8n_source, self.n8n_error = "", None, None
            N8N_FILE.unlink(missing_ok=True)
        return self.channel_status()

    # ---------------------------------------------------------------- connect from the dashboard
    def connect_telegram(self, token: str) -> dict:
        token = (token or "").strip()
        if self.token_source == "env":
            raise ValueError("The bot token is already set by TELEGRAM_BOT_TOKEN in IntelliJ's run settings.")
        if not re.fullmatch(r"\d{5,}:[A-Za-z0-9_-]{30,}", token):
            raise ValueError("That doesn't look like a bot token. It looks like 123456789:AAH… and comes from @BotFather.")
        try:
            me = _post_json(f"{API}/bot{token}/getMe", {}, timeout=12)
        except urllib.error.HTTPError as e:
            if e.code in (401, 404):
                raise ValueError("Telegram rejected this token. Copy it again from @BotFather (or send /token there).")
            raise ValueError(f"Telegram answered HTTP {e.code}. Try again in a minute.")
        except Exception as e:
            raise ValueError(f"Can't reach Telegram ({type(e).__name__}). Check the internet connection.")
        username = (me.get("result") or {}).get("username")
        with self.lock:
            if token != self.token:                      # a different bot: old subscriptions don't apply
                self.chats.clear()
                self._save_chats()
            self.token, self.bot, self.token_source, self.telegram_error = token, username, "dashboard", None
            CONFIG_FILE.write_text(json.dumps({"token": token, "bot": username}))
        self.start_bot()
        return self.channel_status()

    def disconnect_telegram(self) -> dict:
        if self.token_source == "env":
            raise ValueError("This token comes from TELEGRAM_BOT_TOKEN in IntelliJ's run settings; remove it there.")
        with self.lock:
            self._poll_gen += 1                         # stops the polling thread
            self.token, self.bot, self.token_source, self.telegram_error = "", None, None, None
            self.chats.clear()
            self._save_chats()
            CONFIG_FILE.unlink(missing_ok=True)
        return self.channel_status()

    # ---------------------------------------------------------------- raise
    def raise_alert(self, kind: str, level: str, title: str, message: str, simulated=False, force=False):
        # irrigation/anomaly/device titles change with the numbers, so cool down per kind
        key = f"{kind}:{title}" if kind == "disease" else kind
        now = time.time()
        with self.lock:
            if not force and now - self.last_sent.get(key, 0) < COOLDOWN.get(kind, 300):
                return None
            self.last_sent[key] = now
        alert = dict(ts=datetime.now().strftime("%Y-%m-%d %H:%M:%S"), kind=kind, level=level,
                     title=("[SIMULATED] " if simulated else "") + title, message=message, channels="")
        alert["id"] = warehouse.insert_alert(alert)
        threading.Thread(target=self._deliver, args=(alert,), daemon=True).start()
        return alert

    def _deliver(self, alert: dict):
        sent = []
        if self.token and self.chats:
            text = f"{ICON.get(alert['level'], '•')} *{alert['title']}*\n{alert['message']}\n_{alert['ts']}_"
            ok = 0
            for chat in list(self.chats):
                try:
                    _post_json(f"{API}/bot{self.token}/sendMessage",
                               {"chat_id": chat, "text": text, "parse_mode": "Markdown"})
                    ok += 1
                    self.telegram_error = None
                except Exception as e:
                    self.telegram_error = f"{type(e).__name__}: {e}"[:160]
            if ok:
                sent.append("telegram")
        if self.n8n:
            try:
                _post(self.n8n, {**{k: alert[k] for k in ("ts", "kind", "level", "title", "message")},
                                 "text": alert_text(alert)})
                sent.append("n8n")
                self.n8n_error = None
            except Exception as e:
                self.n8n_error = f"{type(e).__name__}: {e}"[:160]
        alert["channels"] = ", ".join(sent) or "dashboard only"
        warehouse.update_alert_channels(alert["id"], alert["channels"])
        self.on_alert(alert)

    # ---------------------------------------------------------------- bot commands
    def start_bot(self):
        if self.token:
            self._poll_gen += 1
            threading.Thread(target=self._poll, args=(self._poll_gen, self.token), daemon=True).start()

    def _save_chats(self):
        CHATS_FILE.write_text(json.dumps(sorted(self.chats)))

    def _reply(self, chat, text):
        try:
            _post_json(f"{API}/bot{self.token}/sendMessage", {"chat_id": chat, "text": text, "parse_mode": "Markdown"})
        except Exception as e:
            self.telegram_error = f"{type(e).__name__}: {e}"[:160]

    def _poll(self, gen, token):
        offset = None
        if not self.bot:                                 # token from the environment: learn the bot's name
            try:
                self.bot = (_post_json(f"{API}/bot{token}/getMe", {}, timeout=12).get("result") or {}).get("username")
            except Exception:
                pass
        while gen == self._poll_gen:
            try:
                payload = {"timeout": 25, "allowed_updates": ["message"]}
                if offset is not None:
                    payload["offset"] = offset
                res = _post_json(f"{API}/bot{token}/getUpdates", payload, timeout=35)
                if gen != self._poll_gen:                  # disconnected or replaced while we waited
                    return
                self.telegram_error = None
                for u in res.get("result", []):
                    offset = u["update_id"] + 1
                    msg = u.get("message") or {}
                    chat = (msg.get("chat") or {}).get("id")
                    words = (msg.get("text") or "").strip().split()
                    text = words[0].split("@")[0].lower() if words else ""   # "/start agrisense" from the link
                    if not chat:
                        continue
                    if text == "/start":
                        self.chats.add(chat)
                        self._save_chats()
                        self._reply(chat, "✅ Subscribed to AgriSense field alerts.\n/status for live readings, /stop to unsubscribe.")
                    elif text == "/stop":
                        self.chats.discard(chat)
                        self._save_chats()
                        self._reply(chat, "You won't get alerts any more. /start to subscribe again.")
                    elif text == "/status":
                        self._reply(chat, self.status_text())
                    else:
                        self._reply(chat, "Commands: /status, /start, /stop")
            except urllib.error.HTTPError as e:
                if gen != self._poll_gen:
                    return
                if e.code == 409:                         # an older poll for the same bot is still open
                    time.sleep(5)
                    continue
                self.telegram_error = f"HTTP {e.code} from Telegram - check the bot token"
                time.sleep(30)
            except Exception as e:
                self.telegram_error = f"{type(e).__name__}: {e}"[:160]
                time.sleep(10)
