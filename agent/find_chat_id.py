"""Print the chat ID(s) the bot can see: private chats and groups it was added to (IDs are not secrets)."""
import os

import requests

tok = os.environ["TELEGRAM_BOT_TOKEN"]
r = requests.get(f"https://api.telegram.org/bot{tok}/getUpdates",
                 params={"allowed_updates": '["message","my_chat_member"]'}, timeout=30)
if not r.ok:
    raise SystemExit(f"Telegram HTTP {r.status_code}: {r.text[:200]}")
seen = {}
for u in r.json().get("result", []):
    c = (u.get("message") or u.get("my_chat_member") or {}).get("chat") or {}
    if c.get("id") is not None:
        seen[c["id"]] = (c.get("type"), c.get("title") or c.get("first_name", ""))
if not seen:
    print("::error title=Nothing found::Add the bot to your group (or message it), then run this again within a few minutes.")
for cid, (kind, name) in seen.items():
    print(f"::notice title=Chat ID::{cid} ({kind}: {name})")
me = requests.get(f"https://api.telegram.org/bot{tok}/getMe", timeout=30).json()
print(f"::notice title=Bot::@{me.get('result', {}).get('username')}")
