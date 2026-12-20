# Lucknow Fresher Job Alert Bot

A lightweight, **zero-dependency Python 3.12** job alert bot built to run 24x7 for free on **GitHub Actions** every 30 minutes.

## Categories Tracked (Lucknow, 0–2 yrs, Day Shift)

1. **Rooftop Solar**
2. **Electronics / Inverter / UPS / Biomedical Field Service**
3. **CCTV & Security Technician**
4. **Back-Office / Operations Support**

## Features

- Fetches jobs from **Google News RSS** (including `naukri.com`, `indeed.com`, `apna.co`), optional custom RSS feeds, and optional **Gmail IMAP** job alert emails.
- Filters out night-shift and senior (4+ yrs) roles.
- Deduplicates using `sent_jobs.json` committed back to the repository so you never get the same job link twice.
- Sends formatted alerts (`Role`, `Company`, `Area`, clickable `Apply Link`) via **Meta WhatsApp Cloud API** with automatic **Telegram Bot API fallback**.

## Quick Start

See [SETUP.md](SETUP.md) for the exact GitHub Secrets and 5-minute setup instructions.

```bash
# Test locally without sending messages
python3 bot.py --dry-run

# Run unit tests
python3 -m unittest test_bot.py -v
```
