# dog1 - AI dog content agent (Petandim)

Drafts one social post a day from `content_plan.csv`, checks it against compliance rules,
and sends it to you on Telegram for review. Step 1 of the build: you approve and post manually.

## How it works

1. A GitHub Actions job runs daily at 9:00 am ET (`.github/workflows/daily.yml`).
2. It finds today's row in `content_plan.csv`.
3. Gemini writes the caption (or video script) and, for image days, the picture.
4. `agent/safety.py` flags banned claims and missing disclosures.
5. The draft and the safety result arrive in your Telegram chat.

## Image mode (no Gemini API billing needed)

Captions and video scripts are pre-written in `content_plan.csv` (columns `caption`, `script`).
Images come from the Gemini app: attach `character_ref.png`, paste the prompt for that day from
`image_prompts.md`, save as JPEG, and add it to `images/` named `YYYY-MM-DD.jpg`.
The daily job sends the caption and your image to Telegram, or tells you if the image is missing.
To use the Gemini API instead, set repo variable/secret `USE_GEMINI_IMAGES=1` and add credits.

## Setup

1. **Telegram bot**: message @BotFather, send `/newbot`, copy the token. Send any message to your new bot,
   then open `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy the `chat.id` number.
2. **Gemini key**: create an API key at Google AI Studio.
3. **Add three repo secrets** (Settings > Secrets and variables > Actions):
   `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`.
4. **Edit `character.md`**: give the dog a name and one detailed written look. Optionally add a
   `character_ref.png` reference image so every post keeps the same dog.
5. **Test**: Actions tab > Daily draft > Run workflow, with `post_date` set to a date in the plan.

## Local dry run (no keys needed)

```bash
DRY_RUN=1 POST_DATE=2026-11-28 python -m agent.run_daily
```

## Rules built into every draft

- The dog is labeled as an AI-generated character and never claims to take Petandim or report results.
- Structure/function language only. No disease, treatment, or income claims.
- Petandim posts carry "independent LifeVantage consultant" and a "talk to your vet" line.
- Always check Petandim posts against LifeVantage's approved claims and the product label.

## Roadmap

- [x] Step 1: daily draft to Telegram (manual posting)
- [ ] Step 2: Approve / Skip buttons and automatic posting through a scheduler API
- [ ] Step 3: HeyGen video on Thursdays
- [ ] Step 4: fully unattended in the cloud

## Plan v2 (current)

`content_plan.csv` is the 46-day plan from 2026-12-01 to 2027-01-15 (change `START` in the generator to shift it). Rules enforced by
`agent/safety.py`: no AI wording, no Petandim or LifeVantage, no vet lines, no disease or income claims, at most 5 hashtags.
The first plan is kept in `archive_v1/`.

Files per day: single image `images/YYYY-MM-DD.jpg`; swipe post `images/YYYY-MM-DD_1.jpg` and `_2.jpg`; reel `videos/YYYY-MM-DD.mp4`.
Gemini prompts are in `image_prompts.md`.

## Automatic posting with Telegram approval

1. **Daily draft** (9:00 am ET) sends the images or reel, caption and safety result to the Telegram chat with
   **Approve & post** and **Skip today** buttons. If the files are not in the repo yet, it says so and posts nothing.
2. **Approvals** workflow (every ~5 minutes) reads the taps. Approve posts to Instagram; Skip does nothing.
   If `TELEGRAM_CHAT_ID` is a group, any member of the group can tap. The group sees who approved.
   `state/status.json` records what was posted so nothing posts twice.
3. Results come back to Telegram. Posts that fail the safety check never get a button.
