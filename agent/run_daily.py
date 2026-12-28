"""Draft today's post and send it to Telegram for review.

Env vars:
  GEMINI_API_KEY, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID  (required unless DRY_RUN=1)
  POST_DATE   YYYY-MM-DD to draft (default: today in America/New_York)
  DRY_RUN=1   print the prompts and skip all API calls
"""
import datetime as dt
import os
import pathlib
import sys
import zoneinfo

from agent import draft, plan, safety

OUT = pathlib.Path(__file__).resolve().parent.parent / "out"


SECRET_VARS = ("GEMINI_API_KEY", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "INSTAGRAM_ACCESS_TOKEN")


def scrub(text):
    for var in SECRET_VARS:
        val = os.getenv(var)
        if val:
            text = text.replace(val, "***")
    return text


def stage(name, fn):
    """Run one step. On failure print a GitHub error annotation and return None."""
    try:
        result = fn()
        return True if result is None else result
    except Exception as e:  # noqa: BLE001
        msg = scrub(f"{type(e).__name__}: {e}")[:600]
        print(f"::error title={name} failed::{msg}")
        return None


def today_et():
    return dt.datetime.now(zoneinfo.ZoneInfo("America/New_York")).strftime("%Y-%m-%d")


SENT = OUT.parent / "state" / "sent.json"
STATUS = OUT.parent / "state" / "status.json"

# Brandon's request (Dec 21, 2026): no approval step until Jan 7, 2027. Posts dated on or before
# this day are published automatically right after the safety check passes. From the next day on,
# the normal Approve button returns. Override with the AUTO_POST_UNTIL repo variable (YYYY-MM-DD),
# or set it to "off" to turn auto-posting off.
AUTO_POST_UNTIL = "2027-01-07"


def auto_post_enabled(date):
    limit = (os.getenv("AUTO_POST_UNTIL") or AUTO_POST_UNTIL).strip()
    return limit.lower() != "off" and date <= limit


def post_status(date):
    import json
    return json.loads(STATUS.read_text()).get(date) if STATUS.exists() else None


def set_post_status(date, value):
    import json
    STATUS.parent.mkdir(exist_ok=True)
    data = json.loads(STATUS.read_text()) if STATUS.exists() else {}
    data[date] = value
    STATUS.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")


def already_sent(date):
    import json
    return SENT.exists() and date in json.loads(SENT.read_text())


def mark_sent(date):
    import json
    SENT.parent.mkdir(exist_ok=True)
    data = json.loads(SENT.read_text()) if SENT.exists() else {}
    data[date] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    SENT.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")


def main():
    date = os.getenv("POST_DATE") or today_et()
    # Several cron triggers exist as a safety net (GitHub sometimes drops one). Only the first sends.
    if os.getenv("GITHUB_EVENT_NAME") == "schedule":
        # Triggers are listed in UTC for both winter (EST) and summer (EDT). Only act once it is
        # 5 am New York time or later. GitHub has been starting scheduled runs 6+ hours late
        # (Dec 22-27 runs began around noon New York time), so any hour from 5 to 23 counts.
        # The ET date is used for the post, so a late run still posts the right day, once.
        hour = dt.datetime.now(zoneinfo.ZoneInfo("America/New_York")).hour
        if hour < 5:
            print(f"It is {hour}:xx in New York, before 5 am. Skipping this trigger.")
            return 0
        if already_sent(date):
            print(f"Draft for {date} was already sent. Nothing to do.")
            return 0
    row = plan.get_row(date)
    if not row:
        msg = f"No post planned for {date}. Nothing to do."
        print(msg)
        # On a manual run, tell the user in Telegram so a silent result is never confusing.
        if os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch" and os.getenv("TELEGRAM_BOT_TOKEN"):
            from agent import telegram
            telegram.send_message(msg)
        return 0

    print(f"Drafting {row['date']} ({row['day']}) - {row['format']} - {row['pillar']} / {row['intent']}")

    if os.getenv("DRY_RUN") == "1":
        print("\n--- CAPTION PROMPT ---\n" + draft.caption_prompt(row))
        if row["format"] == "image":
            print("\n--- IMAGE PROMPT ---\n" + draft.image_prompt(row))
        return 0

    from agent import telegram

    OUT.mkdir(exist_ok=True)
    failed = False

    caption = stage("Caption", lambda: draft.get_caption(row))
    if caption is None:
        return 1
    issues = safety.check(row, caption)
    (OUT / f"{date}.txt").write_text(caption, encoding="utf-8")

    header = f"Draft for {row['date']} ({row['day']}) - {row['format']} - {row['pillar']}"
    fmt = row["format"]
    ready = False  # True when every file needed to post is in the repo
    if fmt in ("image", "carousel"):
        imgs = draft.find_images(date)
        need = 1 if fmt == "image" else 2
        if len(imgs) < need and os.getenv("USE_GEMINI_IMAGES") == "1" and os.getenv("GEMINI_API_KEY") and fmt == "image":
            img = stage("Gemini image", lambda: draft.make_image(row, OUT / f"{date}.png"))
            if img is None:
                failed = True
            else:
                imgs = [img]
        if len(imgs) >= need:
            ready = True
            if fmt == "image":
                step = lambda: telegram.send_photo(imgs[0], header)
            else:
                step = lambda: telegram.send_media_group(imgs, header)
            if stage("Telegram photo", step) is None:
                return 1
        else:
            stage("Telegram", lambda: telegram.send_message(
                header + f"\nIMAGES NOT READY ({len(imgs)} of {need}). Add them to images/ "
                "(see image_prompts.md). Nothing will be posted today."))
    else:
        vid = draft.find_video(date)
        script = (row.get("script") or "").strip()
        if vid is not None:
            ready = True
            if stage("Telegram video", lambda: telegram.send_video(vid, header)) is None:
                return 1
        else:
            note = header + "\nREEL NOT READY. Add videos/" + date + ".mp4 to the repo. Nothing will be posted today."
            if script:
                note += "\n\nSCRIPT:\n" + script
            if stage("Telegram", lambda: telegram.send_message(note)) is None:
                return 1

    if stage("Telegram caption", lambda: telegram.send_message(caption)) is None:
        return 1
    if issues:
        msg = "SAFETY CHECK FAILED - will NOT post:\n- " + "\n- ".join(issues)
        stage("Telegram", lambda: telegram.send_message(msg))
    elif ready and auto_post_enabled(date):
        if post_status(date):
            stage("Telegram", lambda: telegram.send_message(
                f"{date} is already marked {post_status(date)}. Not posting again."))
        else:
            stage("Telegram", lambda: telegram.send_message(
                f"Safety check passed. Auto-posting {date} to Instagram now (no approval needed until "
                f"{(os.getenv('AUTO_POST_UNTIL') or AUTO_POST_UNTIL).strip()})."))
            from agent import publish_instagram
            os.environ["POST_DATE"] = date
            os.environ.pop("DRY_RUN", None)
            if publish_instagram.main() == 0:
                set_post_status(date, "published")
            else:
                set_post_status(date, "failed")  # publish_instagram already sent the reason to Telegram
                failed = True
    elif ready:
        stage("Telegram", lambda: telegram.send_message(
            "Safety check passed. Anyone in this chat can tap Approve and it posts to Instagram "
            "automatically.",
            buttons=[[("✅ Approve & post", f"approve:{date}"), ("❌ Skip today", f"skip:{date}")]]))
    mark_sent(date)
    if failed:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
