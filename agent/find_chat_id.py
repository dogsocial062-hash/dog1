"""Print the chat ID(s) the bot can see: private chats and groups it was added to (IDs are not secrets)."""
import os

import requests

tok = os.environ["TELEGRAM_BOT_TOKEN"]
r = requests.get(f"https://api.telegram.org/bot{tok}/getUpdates",
                 params={"allowed_updates": '["message","my_chat_member","edited_message","channel_post","callback_query"]'}, timeout=30)
if not r.ok:
    raise SystemExit(f"Telegram HTTP {r.status_code}: {r.text[:200]}")
seen = {}
kinds = [next((k for k in u if k != "update_id"), "?") for u in r.json().get("result", [])]
print(f"::notice title=Updates seen::{len(kinds)} update(s): {', '.join(kinds) or 'none'}")
for u in r.json().get("result", []):
    c = (u.get("message") or u.get("my_chat_member") or u.get("edited_message") or {}).get("chat") or {}
    if c.get("id") is not None:
        seen[c["id"]] = (c.get("type"), c.get("title") or c.get("first_name", ""))
if not seen:
    print("::error title=Nothing found::Add the bot to your group (or message it), then run this again within a few minutes.")
for cid, (kind, name) in seen.items():
    print(f"::notice title=Chat ID::{cid} ({kind}: {name})")
me = requests.get(f"https://api.telegram.org/bot{tok}/getMe", timeout=30).json()
print(f"::notice title=Bot::@{me.get('result', {}).get('username')}")
