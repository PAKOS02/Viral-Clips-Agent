# Free start: see it work without spending money

Total cost: **€0**. Time: about 30 minutes. You need a phone with Telegram and a YouTube or Instagram account.

On the free setup, a free AI (Groq) transcribes the video and picks the clips. Posting runs on Upload-Post's free plan: 10 uploads/month, YouTube + Instagram, no TikTok.

---

## Step 1: Groq key (2 min)
1. Go to **console.groq.com** and sign up (free, no card).
2. Left menu → **API Keys** → **Create API Key** → copy it somewhere safe.

## Step 2: Make up your pipeline password (1 min)
Make a long random password (for example in a password manager), about 30+ characters.
This is your **PIPELINE_API_KEY**. You'll paste the same value in two places.

## Step 3: Telegram bot for approvals (3 min)
1. In Telegram, open **@BotFather** → send `/newbot` → give it any name → copy the **token** it sends you.
2. Open your new bot and send it any message (e.g. "hi").
3. In a browser open `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates` (put your token in place of `<YOUR_TOKEN>`).
4. Find `"chat":{"id":123456789` and copy that number. This is your **chat ID**.

## Step 4: Upload-Post (5 min)
1. Sign up at **upload-post.com** (Free plan).
2. Create a **profile**, e.g. named `main`.
3. Connect your **YouTube** and **Instagram** accounts to that profile.
4. Go to **API Keys** and copy your key.

## Step 5: GitHub (5 min)
Open https://github.com/PAKOS02/Viral-Clips-Agent → **Settings** → **Secrets and variables** → **Actions**.

**Secrets** tab → *New repository secret*, add these three:

| Name | Value |
|---|---|
| `GROQ_API_KEY` | from step 1 |
| `PIPELINE_API_KEY` | from step 2 |
| `UPLOAD_POST_API_KEY` | from step 4 |

**Variables** tab → *New repository variable*:

| Name | Value |
|---|---|
| `BASE44_APP_URL` | `https://lurking-clip-flow-engine.base44.app` |

## Step 6: Base44 (5 min)
1. Open the app in the Base44 editor. The builder chat is waiting for secrets; enter:
   - `PIPELINE_API_KEY`: same value as step 2
   - `TELEGRAM_BOT_TOKEN`: from step 3
   - `TELEGRAM_CHAT_ID`: from step 3

   (If the form isn't there anymore: app **Dashboard → Secrets**.)
2. Open the app (https://lurking-clip-flow-engine.base44.app) → **Accounts** → add two:
   - platform **youtube_shorts**, your handle, **pipeline_account_id = `main`** (the Upload-Post profile name)
   - platform **instagram_reels**, your handle, **pipeline_account_id = `main`**
3. **Campaigns** → add one, e.g. "Test", with **rights_basis = own**.

## Step 7: Give it a video (2 min)
For the first test use **your own video, 10–30 minutes long**, with someone talking on camera.
Short is better: it uses less of the free daily allowance and finishes faster.

In the app → **Clips** → **New clip**:
- Title: anything
- Source URL: link to the video. A YouTube link or a Google Drive link set to "Anyone with the link" both work.
- Campaign: Test
- Status: **queued**

## Step 8: Run it (1 click)
GitHub repo → **Actions** → **Clip engine** → **Run workflow**:
- max_jobs: `1`
- **untick** publish_live (first test: no posting)

Then wait about 15–25 minutes.

## Step 9: Approve on your phone
Telegram pings you once per clip, with the hook, score, a **Watch** link, and **Approve / Reject** links.
You can also see everything in the app under **Clips**.

## Step 10: Post (when you're happy)
Run the workflow again with **publish_live ticked**. Approved clips are scheduled on Upload-Post at the next good posting time. After that, the automatic run every 3 hours takes over.

---

## Free-plan limits
| | Free limit | What it means |
|---|---|---|
| Groq (picking clips) | 200K tokens/day | about 2 long episodes or 5–6 short videos a day |
| Upload-Post | 10 uploads/month, no TikTok | about 5 clips if each goes to YouTube and Instagram |
| GitHub Actions | unlimited (public repo) | the every-3-hours run is free |
| Base44 auto-discovery | needs Base44 Builder plan | on a lower plan, add videos by hand as in step 7 |

## If something goes wrong
- **Run is green but nothing happened**: open the run log. "Skipping run, not configured yet" lists the missing setting.
- **"Sign in to confirm you're not a bot"**: YouTube blocked GitHub's server. Use a Google Drive link to the video file instead.
- **"Groq free daily token limit reached"**: wait until tomorrow and set the clip back to `queued`.
- **No Telegram message**: check `TELEGRAM_CHAT_ID`, and that you sent your bot a message first.

## Upgrading later
- Better clip picking: add an `ANTHROPIC_API_KEY` GitHub secret ($5 credit). It switches to Claude automatically.
- TikTok (Creator Rewards needs 61s+ clips): Upload-Post Basic ($24/mo), connect TikTok, then add a `tiktok` account in Base44. The pipeline then starts making 61–75s cuts automatically.
