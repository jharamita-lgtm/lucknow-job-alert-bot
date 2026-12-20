# SETUP.md — Lucknow Fresher Job Alert Bot (24x7 Free on GitHub Actions)

This bot runs **every 30 minutes** on GitHub Actions (`ubuntu-latest`) with **zero external Python dependencies**, so it starts quickly and works even when your PC is off.

---

## 1. Upload to GitHub

1. Create a new **public** (unlimited free Actions minutes) or **private** (2,000 free minutes/month — ~720–1,440 mins/month at 30-min intervals) GitHub repository.
2. Push this folder to the repo's default branch (`main`).
3. Confirm `.github/workflows/lucknow-job-alerts.yml` exists in the repo.
4. Go to **Settings → Actions → General → Workflow permissions** and select **Read and write permissions**, then click **Save** (so the workflow can commit `sent_jobs.json` back to prevent duplicate alerts).

---

## 2. Exact GitHub Secrets to Add

Go to your GitHub repo → **Settings → Secrets and variables → Actions → New repository secret**.

### A. Primary: Meta WhatsApp Cloud API (Recommended)

| Secret Name | Required? | Example / Where to get it |
|---|---|---|
| `WHATSAPP_TOKEN` | Yes (for WhatsApp) | Permanent System User token or temporary token from Meta Developers → WhatsApp → API Setup |
| `WHATSAPP_PHONE_NUMBER_ID` | Yes (for WhatsApp) | Numeric **Phone number ID** from Meta Developers → WhatsApp → API Setup (NOT the phone number itself) |
| `WHATSAPP_TO_NUMBER` | Yes (for WhatsApp) | Your WhatsApp number with country code, digits only (e.g. `919876543210`) |
| `WHATSAPP_API_VERSION` | Optional | Defaults to `v21.0` |
| `WHATSAPP_TEMPLATE_NAME` | Optional | Only if you want to send outside the 24-hour customer service window using an approved 4-parameter template (`Role`, `Company`, `Area`, `Apply Link`) |
| `WHATSAPP_TEMPLATE_LANG` | Optional | Defaults to `en_US` |

> **24-hour window tip:** With Meta WhatsApp Cloud API, plain text messages only deliver if you have sent a message to your WhatsApp Business test number in the last 24 hours. If the window expires, the bot **automatically falls back to Telegram** (if configured) or you can set `WHATSAPP_TEMPLATE_NAME`.

---

### B. Fallback: Telegram Bot API (Free, Instant, No 24-Hour Window)

| Secret Name | Required? | Example / Where to get it |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | Yes (for Telegram fallback) | Create a bot via `@BotFather` on Telegram (`/newbot`) and copy the token |
| `TELEGRAM_CHAT_ID` | Yes (for Telegram fallback) | Send a message to your new bot, then open `https://api.telegram.org/bot<TOKEN>/getUpdates` in your browser and copy `chat.id` |
| `NOTIFY_BOTH` | Optional | Set to `true` to send alerts to **both** WhatsApp and Telegram. Defaults to `false` (Telegram used only as fallback if WhatsApp is unset or fails). |

---

### C. Optional: Gmail IMAP Alerts (Naukri, Indeed, Apna)

Adding Gmail IMAP lets the bot parse direct job alert emails from **Naukri**, **Indeed**, and **Apna** in addition to Google News RSS feeds.

| Secret Name | Required? | Example / Where to get it |
|---|---|---|
| `GMAIL_USER` | Optional | Your Gmail address (e.g. `you@gmail.com`) |
| `GMAIL_APP_PASSWORD` | Optional | 16-character Google **App Password** (NOT your regular Gmail password). Enable 2-Step Verification → Google Account → Security → App passwords. |
| `GMAIL_IMAP_HOST` | Optional | Defaults to `imap.gmail.com` |
| `GMAIL_IMAP_MAILBOX` | Optional | Defaults to `INBOX` (you can also set a label like `JobAlerts`) |

**Recommended job alerts to create in your email:**
- **Naukri:** `Rooftop Solar`, `Inverter UPS Technician`, `Biomedical Engineer Fresher`, `CCTV Technician`, `Back Office Executive` — Location: **Lucknow**, Exp: **0–2 yrs**
- **Indeed:** Same keywords, Location: **Lucknow, Uttar Pradesh**, Daily/Instant email alert
- **Apna:** Same categories, Location: **Lucknow**, Fresher/Day shift

---

### D. Optional Tuning Secrets

| Secret Name | Default | Purpose |
|---|---|---|
| `EXTRA_RSS_FEEDS` | *(empty)* | Comma-separated extra RSS/Atom feed URLs to monitor |
| `MAX_ALERTS_PER_RUN` | `10` | Maximum alerts sent per 30-minute run (prevents spam on first run) |

---

## 3. Test Immediately (Manual Run)

1. Open your GitHub repo → **Actions** tab → **Lucknow Job Alerts**.
2. Click **Run workflow**.
3. First try with `dry_run = true` to verify RSS/Gmail fetching in the logs without sending messages.
4. Then run with `dry_run = false` to receive real alerts and confirm `sent_jobs.json` gets committed back automatically.

---

## 4. Run Locally (Optional)

```bash
python3 bot.py --dry-run
```

Run unit tests:

```bash
python3 -m unittest test_bot.py -v
```
