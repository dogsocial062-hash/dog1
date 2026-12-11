"""Minimal Telegram helpers (send text and photos to your chat)."""
import json
import os

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# Retry brief network errors (connection resets, 429/5xx) so one hiccup cannot stop a post.
_retry = Retry(total=5, connect=5, read=5, backoff_factor=1.5,
               status_forcelist=(429, 500, 502, 503, 504), allowed_methods=None)
_session = requests.Session()
_session.mount("https://", HTTPAdapter(max_retries=_retry))



def _api(method):
    return f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/{method}"


def _check(r):
    # Never include the URL in errors: it contains the bot token.
    if not r.ok:
        raise RuntimeError(f"Telegram HTTP {r.status_code}: {r.text[:200]}")


def send_message(text, buttons=None):
    """Send text. buttons = [[(label, callback_data), ...]] adds tap buttons under the message."""
    data = {"chat_id": os.environ["TELEGRAM_CHAT_ID"], "text": text[:4096]}
    if buttons:
        data["reply_markup"] = json.dumps(
            {"inline_keyboard": [[{"text": t, "callback_data": c} for t, c in row] for row in buttons]})
    r = _session.post(_api("sendMessage"), data=data, timeout=30)
    _check(r)


def get_updates(offset=None):
    params = {"timeout": 0, "allowed_updates": json.dumps(["callback_query"])}
    if offset is not None:
        params["offset"] = offset
    r = _session.get(_api("getUpdates"), params=params, timeout=30)
    _check(r)
    return r.json().get("result", [])


def answer_callback(callback_id, text=""):
    try:
        _session.post(_api("answerCallbackQuery"),
                      data={"callback_query_id": callback_id, "text": text[:200]}, timeout=30)
    except Exception as e:  # noqa: BLE001  (cosmetic; the relay may already have answered)
        print(f"answer_callback skipped: {type(e).__name__}")


def clear_buttons(chat_id, message_id):
    try:
        _session.post(_api("editMessageReplyMarkup"),
                      data={"chat_id": chat_id, "message_id": message_id,
                            "reply_markup": json.dumps({"inline_keyboard": []})}, timeout=30)
    except Exception as e:  # noqa: BLE001  (cosmetic; must never block a post)
        print(f"clear_buttons skipped: {type(e).__name__}")


def send_photo(path, caption=""):
    with open(path, "rb") as f:
        r = _session.post(
            _api("sendPhoto"),
            data={"chat_id": os.environ["TELEGRAM_CHAT_ID"], "caption": caption[:1024]},
            files={"photo": f},
            timeout=60,
        )
    _check(r)


def send_media_group(paths, caption=""):
    """Send 2-10 photos as one album (the first photo carries the caption)."""
    media, files = [], {}
    for i, path in enumerate(paths):
        key = f"p{i}"
        files[key] = open(path, "rb")
        item = {"type": "photo", "media": f"attach://{key}"}
        if i == 0 and caption:
            item["caption"] = caption[:1024]
        media.append(item)
    try:
        r = _session.post(_api("sendMediaGroup"),
                          data={"chat_id": os.environ["TELEGRAM_CHAT_ID"], "media": json.dumps(media)},
                          files=files, timeout=120)
    finally:
        for f in files.values():
            f.close()
    _check(r)


def send_video(path, caption=""):
    with open(path, "rb") as f:
        r = _session.post(
            _api("sendVideo"),
            data={"chat_id": os.environ["TELEGRAM_CHAT_ID"], "caption": caption[:1024]},
            files={"video": f},
            timeout=300,
        )
    _check(r)
