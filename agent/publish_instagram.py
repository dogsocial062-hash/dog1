"""Publish one approved post (single image, swipe carousel or reel) to Instagram.

Manual only: run the "Publish to Instagram" workflow after you approve the Telegram draft.

Env vars:
  INSTAGRAM_ACCESS_TOKEN, INSTAGRAM_USER_ID   (required unless DRY_RUN=1)
  TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID        (confirmation message)
  POST_DATE   YYYY-MM-DD to publish (required)
  FORCE=1     publish even if the safety check flags the caption (not recommended)
  DRY_RUN=1   run every check and print what would be sent, but do not call Instagram
"""
import os
import sys
import time

import requests

from agent import draft, plan, safety

HOSTS = ("https://graph.instagram.com/v21.0", "https://graph.facebook.com/v21.0")
RAW = "https://raw.githubusercontent.com/{repo}/main/images/{name}"
SECRETS = ("INSTAGRAM_ACCESS_TOKEN", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")


def scrub(text):
    for var in SECRETS:
        val = os.getenv(var)
        if val:
            text = text.replace(val, "***")
    return text


def fail(msg):
    print(f"::error title=Instagram publish failed::{scrub(msg)[:600]}")
    notify("Instagram post NOT published: " + scrub(msg)[:300])
    return 1


def notify(text):
    if os.getenv("TELEGRAM_BOT_TOKEN") and os.getenv("TELEGRAM_CHAT_ID"):
        from agent import telegram
        try:
            telegram.send_message(text)
        except Exception as e:  # noqa: BLE001
            print(scrub(f"Telegram notice failed: {e}"))


def call(method, url, **kw):
    r = requests.request(method, url, timeout=60, **kw)
    if not r.ok:
        raise RuntimeError(f"Instagram HTTP {r.status_code}: {scrub(r.text)[:400]}")
    return r.json()


def pick_host(uid, token):
    """Find which Graph host accepts this token (Instagram-login vs Facebook-login tokens)."""
    errors = []
    for host in HOSTS:
        try:
            info = call("GET", f"{host}/{uid}", params={"fields": "username", "access_token": token})
            print(f"Token OK on {host.split('/')[2]} for @{info.get('username', '?')}")
            return host
        except Exception as e:  # noqa: BLE001
            errors.append(f"{host.split('/')[2]}: {e}")
    raise RuntimeError("Token rejected by both hosts. " + " | ".join(errors))


def wait_ready(host, container, token, tries, pause):
    for _ in range(tries):
        status = call("GET", f"{host}/{container}",
                      params={"fields": "status_code", "access_token": token}).get("status_code")
        print("Container status:", status)
        if status == "FINISHED":
            return True
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Container status {status}.")
        time.sleep(pause)
    raise RuntimeError(f"Container not ready after {tries * pause} seconds.")


def public_url(repo, folder, name):
    return f"https://raw.githubusercontent.com/{repo}/main/{folder}/{name}"


def main():
    date = os.getenv("POST_DATE", "").strip()
    if not date:
        return fail("POST_DATE is required (YYYY-MM-DD).")
    row = plan.get_row(date)
    if not row:
        return fail(f"No post planned for {date}.")
    fmt = row["format"]
    if fmt not in ("image", "carousel", "video"):
        return fail(f"Unknown format '{fmt}' for {date}.")

    repo = os.getenv("GITHUB_REPOSITORY", "dogsocial062-hash/dog1")
    if fmt == "video":
        vid = draft.find_video(date)
        if vid is None:
            return fail(f"videos/{date}.mp4 is missing. Add it to the repo first.")
        urls = [public_url(repo, "videos", vid.name)]
    else:
        imgs = draft.find_images(date)
        need = 1 if fmt == "image" else 2
        if len(imgs) < need:
            return fail(f"Need {need} image(s) for {date}, found {len(imgs)}. Add them to images/ first.")
        if any(i.suffix.lower() not in (".jpg", ".jpeg") for i in imgs):
            return fail("Instagram needs JPEG images. Convert to .jpg.")
        urls = [public_url(repo, "images", i.name) for i in imgs]

    caption = draft.get_caption(row)
    issues = safety.check(row, caption)
    if issues and os.getenv("FORCE") != "1":
        return fail("Safety check flagged this post, not publishing: " + "; ".join(issues))
    print(f"Post {date} ({fmt}): {len(caption)} chars, {len(urls)} file(s): " + ", ".join(urls))

    token = os.getenv("INSTAGRAM_ACCESS_TOKEN", "").strip().strip("\"'").removeprefix("Bearer ").strip()
    uid = os.getenv("INSTAGRAM_USER_ID", "").strip().strip("\"'")
    # Safe diagnostics (no secret value): shape only.
    print(f"Token shape: length={len(token)}, prefix={token[:4]!r}, has_space={' ' in token}, user_id_digits={uid.isdigit()}")
    if os.getenv("DRY_RUN") == "1":
        if token and uid:  # read-only check that the saved secrets work
            try:
                pick_host(uid, token)
            except Exception as e:  # noqa: BLE001
                return fail(f"Token check failed: {e}")
        else:
            print("Secrets not set; skipping token check.")
        print("DRY_RUN: would create a container and publish. Caption:\n" + caption)
        return 0

    if not (token and uid):
        return fail("INSTAGRAM_ACCESS_TOKEN and INSTAGRAM_USER_ID secrets are required.")
    try:
        host = pick_host(uid, token)
        # Files must be publicly reachable, so check before asking Instagram to fetch them.
        for u in urls:
            head = requests.head(u, timeout=30, allow_redirects=True)
            if not head.ok:
                return fail(f"File not reachable (HTTP {head.status_code}): {u}. Is it committed and the repo public?")

        if fmt == "image":
            container = call("POST", f"{host}/{uid}/media",
                             data={"image_url": urls[0], "caption": caption, "access_token": token})["id"]
            wait_ready(host, container, token, 10, 6)
        elif fmt == "carousel":
            children = []
            for u in urls:
                cid = call("POST", f"{host}/{uid}/media",
                           data={"image_url": u, "is_carousel_item": "true", "access_token": token})["id"]
                wait_ready(host, cid, token, 10, 6)
                children.append(cid)
            container = call("POST", f"{host}/{uid}/media",
                             data={"media_type": "CAROUSEL", "children": ",".join(children),
                                   "caption": caption, "access_token": token})["id"]
            wait_ready(host, container, token, 10, 6)
        else:  # reel
            container = call("POST", f"{host}/{uid}/media",
                             data={"media_type": "REELS", "video_url": urls[0], "caption": caption,
                                   "share_to_feed": "true", "access_token": token})["id"]
            wait_ready(host, container, token, 40, 10)

        media_id = call("POST", f"{host}/{uid}/media_publish",
                        data={"creation_id": container, "access_token": token})["id"]
        try:
            link = call("GET", f"{host}/{media_id}",
                        params={"fields": "permalink", "access_token": token}).get("permalink", "")
        except Exception:  # noqa: BLE001
            link = ""
    except Exception as e:  # noqa: BLE001
        notify(f"Instagram publish FAILED for {date}.")
        return fail(f"{type(e).__name__}: {e}")

    print("Published", media_id, link)
    notify(f"Published to Instagram: {date}\n{link}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
