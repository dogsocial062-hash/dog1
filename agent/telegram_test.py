"""Send a test message with a button to a given chat ID, and report what kind of chat it is."""
import json
import os
import sys

import requests

tok = os.environ["TELEGRAM_BOT_TOKEN"]
chat = os.environ["TEST_CHAT_ID"].strip()
api = f"https://api.telegram.org/bot{tok}/"

info = requests.get(api + "getChat", params={"chat_id": chat}, timeout=30)
if info.ok:
    c = info.json()["result"]
    print(f"::notice title=Chat::{c.get('type')} - {c.get('title') or c.get('first_name', '')} (id {c['id']})")
else:
    print(f"::error title=getChat failed::{info.text[:200]}")

r = requests.post(api + "sendMessage", data={
    "chat_id": chat,
    "text": "Kona test message. Tap the button so I can confirm approvals work in this chat.",
    "reply_markup": json.dumps({"inline_keyboard": [[{"text": "✅ Test tap", "callback_data": "test:ok"}]]}),
}, timeout=30)
if r.ok:
    print("::notice title=Sent::Test message delivered.")
else:
    print(f"::error title=sendMessage failed::{r.text[:300]}")
    sys.exit(1)
