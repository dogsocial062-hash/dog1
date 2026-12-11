"""Check Telegram for Approve / Skip taps and post approved drafts to Instagram.

Runs every few minutes from the "Approvals" workflow. Only taps made in TELEGRAM_CHAT_ID count (a private chat or a group: any member of that chat can tap).
state/status.json remembers what was already posted or skipped so nothing posts twice.
"""
import json
import os
import pathlib
import sys

from agent import plan, publish_instagram, telegram

STATE = pathlib.Path(__file__).resolve().parent.parent / "state" / "status.json"


def load():
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def save(state):
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")


def main():
    chat = str(os.environ["TELEGRAM_CHAT_ID"])
    pushed = os.getenv("TELEGRAM_UPDATE", "").strip()
    if pushed:
        # Instant mode: the SiteGround relay forwarded one tap straight from Telegram.
        updates = [json.loads(pushed)]
    else:
        try:
            updates = telegram.get_updates()
        except RuntimeError as e:
            if "409" in str(e):  # a webhook is active, so Telegram will not hand out polled updates
                print("Webhook is active: taps arrive through the relay. Nothing to poll.")
                return 0
            raise
    if not updates:
        print("No new taps.")
        return 0
    state = load()
    code = 0
    for u in updates:
        if not pushed:
            # Confirm each update right away so a crash can never cause a second post.
            telegram.get_updates(offset=u["update_id"] + 1)
        cb = u.get("callback_query")
        if not cb or not cb.get("data"):
            continue
        msg = cb.get("message") or {}
        if cb["data"] == "test:ok":  # button from the Telegram test workflow, works in any chat
            who = (cb.get("from") or {}).get("first_name", "Someone")
            telegram.answer_callback(cb["id"], "Tap received.")
            requests_chat = msg.get("chat", {}).get("id")
            if requests_chat is not None:
                os.environ["TELEGRAM_CHAT_ID"], saved = str(requests_chat), os.environ["TELEGRAM_CHAT_ID"]
                telegram.send_message(f"Test OK: tap from {who} received in this chat (id {requests_chat}).")
                os.environ["TELEGRAM_CHAT_ID"] = saved
            continue
        if str(msg.get("chat", {}).get("id")) != chat:
            print("Ignored a tap from another chat.")
            continue
        action, _, date = cb["data"].partition(":")
        if action not in ("approve", "skip") or not plan.get_row(date):
            telegram.answer_callback(cb["id"], "Unknown button.")
            continue
        telegram.clear_buttons(chat, msg.get("message_id"))
        if date in state:
            telegram.answer_callback(cb["id"], f"Already {state[date]}.")
            continue
        if action == "skip":
            state[date] = "skipped"
            save(state)
            telegram.answer_callback(cb["id"], "Skipped.")
            who = (cb.get("from") or {}).get("first_name", "Someone")
            telegram.send_message(f"{who} skipped {date}. Nothing was posted.")
            continue
        who = (cb.get("from") or {}).get("first_name", "Someone")
        try:
            telegram.send_message(f"{who} approved {date}. Posting now...")
        except Exception as e:  # noqa: BLE001  (a notice failing must not stop the post)
            print(f"Notice skipped: {type(e).__name__}")
        telegram.answer_callback(cb["id"], "Approved. Posting now...")
        os.environ["POST_DATE"] = date
        os.environ.pop("DRY_RUN", None)
        if publish_instagram.main() == 0:
            state[date] = "published"
        else:
            state[date] = "failed"  # not retried automatically; see the Telegram message
            code = 1
        save(state)
    return code


if __name__ == "__main__":
    sys.exit(main())
