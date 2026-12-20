#!/usr/bin/env python3
"""
Lucknow Fresher Job Alert Bot (Zero-Dependency Python 3.12)

Runs every 30 minutes on GitHub Actions to fetch fresher/trainee (0-2 yrs, day shift)
jobs in Lucknow across 4 categories:
  1. Rooftop Solar
  2. Electronics / Inverter / UPS / Biomedical Field Service
  3. CCTV & Security Technician
  4. Back-Office / Operations Support

Sources:
  - Google News RSS feeds (covering Naukri, Indeed, Apna, LinkedIn, etc.)
  - Optional extra RSS feeds via EXTRA_RSS_FEEDS env var
  - Optional Gmail IMAP alerts from Naukri, Indeed, and Apna

Notifications:
  - Primary: Meta WhatsApp Cloud API
  - Fallback: Telegram Bot API (used when WhatsApp is unconfigured or fails)
  - Optional: NOTIFY_BOTH=true to send via both channels

Deduplication:
  - Stores already-sent job links in sent_jobs.json committed back to the repo.
"""

from __future__ import annotations

import argparse
import datetime as dt
import email
import hashlib
import html
import imaplib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, asdict
from email.header import decode_header
from html.parser import HTMLParser
from pathlib import Path
from typing import Iterable

SENT_JOBS_PATH = Path(os.environ.get("SENT_JOBS_FILE", "sent_jobs.json"))
USER_AGENT = "LucknowJobAlertBot/1.0 (+https://github.com/actions)"
REQUEST_TIMEOUT = 20
MAX_ALERTS_PER_RUN = int(os.environ.get("MAX_ALERTS_PER_RUN", "10"))
MAX_STORED_JOBS = int(os.environ.get("MAX_STORED_JOBS", "500"))
MAX_JOB_AGE_DAYS = int(os.environ.get("MAX_JOB_AGE_DAYS", "7"))
IMAP_LOOKBACK_DAYS = int(os.environ.get("IMAP_LOOKBACK_DAYS", "3"))

LUCKNOW_AREAS = [
    "Gomti Nagar Extension",
    "Gomti Nagar",
    "Vibhuti Khand",
    "Indira Nagar",
    "Hazratganj",
    "Alambagh",
    "Aliganj",
    "Charbagh",
    "Chinhat",
    "Vikas Nagar",
    "Jankipuram",
    "Mahanagar",
    "Ashiyana",
    "Rajajipuram",
    "Transport Nagar",
    "Amausi",
    "Sultanpur Road",
    "Faizabad Road",
    "Kanpur Road",
    "Sitapur Road",
    "Shaheed Path",
    "Telibagh",
    "Aashiana",
    "Chowk",
    "Aminabad",
    "Niralanagar",
    "Nirala Nagar",
    "Nishatganj",
    "Gomti Nagar Vistaar",
    "Kursi Road",
    "Hardoi Road",
    "Raebareli Road",
    "Vrindavan Yojna",
    "Sushant Golf City",
    "Barabanki",
]

CATEGORY_RULES: list[tuple[str, list[str]]] = [
    (
        "Rooftop Solar",
        [
            "rooftop solar",
            "solar technician",
            "solar installer",
            "solar engineer",
            "solar field",
            "solar site",
            "solar service",
            "solar panel",
            "solar pv",
            "solar maintenance",
            "solar",
        ],
    ),
    (
        "Electronics / Inverter / UPS / Biomedical Field Service",
        [
            "biomedical",
            "bio medical",
            "inverter",
            "ups technician",
            "ups service",
            "ups engineer",
            "stabilizer",
            "field service engineer",
            "field service technician",
            "electronics technician",
            "electronic technician",
            "battery service",
            "medical equipment",
            "diagnostic equipment",
            "home appliance",
            "pcb repair",
        ],
    ),
    (
        "CCTV & Security Technician",
        [
            "cctv",
            "surveillance",
            "biometric",
            "access control",
            "fire alarm",
            "security technician",
            "security system",
            "dvr",
            "nvr",
            "ip camera",
            "camera technician",
            "epabx",
            "intercom",
        ],
    ),
    (
        "Back-Office / Operations Support",
        [
            "back office",
            "back-office",
            "operations support",
            "operation support",
            "operations executive",
            "mis executive",
            "data entry",
            "office executive",
            "office assistant",
            "dispatch executive",
            "service coordinator",
            "coordination executive",
            "admin executive",
            "documentation executive",
        ],
    ),
]

GOOGLE_NEWS_QUERIES: list[tuple[str, str]] = [
    (
        "Rooftop Solar",
        'Lucknow ("rooftop solar" OR "solar technician" OR "solar installer" OR "solar engineer") '
        '(fresher OR trainee OR "0-1" OR "0-2" OR "1 year" OR jobs) when:7d',
    ),
    (
        "Electronics / Inverter / UPS / Biomedical Field Service",
        'Lucknow (inverter OR UPS OR biomedical OR "field service engineer" OR "electronics technician") '
        '(fresher OR trainee OR "0-1" OR "0-2" OR service OR jobs) when:7d',
    ),
    (
        "CCTV & Security Technician",
        'Lucknow (CCTV OR "security technician" OR biometric OR "access control" OR surveillance) '
        '(fresher OR trainee OR technician OR jobs) when:7d',
    ),
    (
        "Back-Office / Operations Support",
        'Lucknow ("back office" OR "operations support" OR "service coordinator" OR "MIS executive" OR "data entry") '
        '(fresher OR trainee OR "day shift" OR "0-2" OR jobs) when:7d',
    ),
]

SITE_SCOPED_QUERIES: list[tuple[str, str]] = [
    (
        "Auto",
        'Lucknow (site:naukri.com OR site:indeed.com OR site:apna.co) '
        '(solar OR inverter OR UPS OR biomedical OR CCTV OR "back office" OR "operations support") '
        '(fresher OR trainee OR technician OR executive) when:7d',
    ),
]

EXCLUDE_PATTERNS = [
    re.compile(r"\bnight\s+shift\b", re.IGNORECASE),
    re.compile(r"\bus\s+shift\b", re.IGNORECASE),
    re.compile(r"\bgraveyard\s+shift\b", re.IGNORECASE),
    re.compile(r"\brotational\s+night\b", re.IGNORECASE),
    re.compile(r"\b(?:[4-9]|1\d)\s*\+?\s*(?:yrs?|years?)\b", re.IGNORECASE),
    re.compile(r"\b(?:senior|sr\.?|lead|principal|head\s+of|director|vp|vice\s+president|architect)\b", re.IGNORECASE),
]


@dataclass
class Job:
    title: str
    company: str
    area: str
    category: str
    link: str
    source: str
    published: str = ""

    @property
    def canonical_link(self) -> str:
        return normalize_url(self.link)

    @property
    def job_id(self) -> str:
        return hashlib.sha256(self.canonical_link.encode("utf-8")).hexdigest()[:16]


class _AnchorExtractor(HTMLParser):
    """Lightweight HTML parser to extract anchor URLs and visible text from alert emails."""

    def __init__(self) -> None:
        super().__init__()
        self.anchors: list[tuple[str, str]] = []
        self._current_href: str | None = None
        self._current_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "a":
            attr_map = {k.lower(): (v or "") for k, v in attrs}
            href = attr_map.get("href", "").strip()
            if href.startswith(("http://", "https://")):
                self._current_href = href
                self._current_text = []

    def handle_data(self, data: str) -> None:
        if self._current_href is not None:
            self._current_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "a" and self._current_href is not None:
            text = re.sub(r"\s+", " ", html.unescape("".join(self._current_text))).strip()
            self.anchors.append((self._current_href, text))
            self._current_href = None
            self._current_text = []


def log(msg: str) -> None:
    ts = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    print(f"[{ts}] {msg}", flush=True)


def normalize_url(url: str) -> str:
    """Strip common tracking query parameters for reliable deduplication."""
    raw = url.strip()
    if not raw:
        return ""
    try:
        parsed = urllib.parse.urlsplit(raw)
    except ValueError:
        return raw

    skip_params = {
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "utm_term",
        "utm_content",
        "fbclid",
        "gclid",
        "ref",
        "src",
        "xp",
        "sid",
        "msg",
    }
    query_items = [
        (k, v)
        for k, v in urllib.parse.parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in skip_params
    ]
    query = urllib.parse.urlencode(sorted(query_items))
    path = parsed.path.rstrip("/") or "/"
    return urllib.parse.urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), path, query, ""))


def classify_category(text: str, fallback: str = "") -> str | None:
    lower = text.lower()
    for category, keywords in CATEGORY_RULES:
        if any(kw in lower for kw in keywords):
            return category
    if fallback and fallback != "Auto":
        return fallback
    return None


def extract_area(text: str) -> str:
    lower = text.lower()
    for area in LUCKNOW_AREAS:
        if area.lower() in lower:
            return f"{area}, Lucknow"
    return "Lucknow"


def extract_company_from_title(title: str, default_source: str = "") -> tuple[str, str]:
    """
    Split common job headline formats into (role, company).
    Examples:
      'Solar Technician - Tata Power Solar - Lucknow - Naukri'
      'CCTV Technician at SecureEye Pvt Ltd | Lucknow'
      'Back Office Executive - ABC Corp'
    """
    cleaned = re.sub(r"\s+", " ", html.unescape(title)).strip()

    # Google News appends ' - SourceName' at the end
    source_suffix = ""
    if " - " in cleaned:
        left, right = cleaned.rsplit(" - ", 1)
        if len(right) <= 35:
            source_suffix = right.strip()
            cleaned = left.strip()

    # Check "Role at Company"
    at_match = re.match(r"^(.+?)\s+at\s+([^|\-–—]+)", cleaned, flags=re.IGNORECASE)
    if at_match:
        role = at_match.group(1).strip()
        company = at_match.group(2).strip(" ,.-|")
        return role, company or (default_source or source_suffix or "See apply link")

    # Check "Role - Company - Location"
    parts = [p.strip() for p in re.split(r"\s+[|\-–—]\s+", cleaned) if p.strip()]
    if len(parts) >= 2:
        role = parts[0]
        candidate = parts[1]
        if candidate.lower() in {"lucknow", "uttar pradesh", "up", "india", "fresher", "trainee"} and len(parts) >= 3:
            candidate = parts[2]
        company = candidate if candidate.lower() not in {"lucknow", "uttar pradesh", "up", "india"} else ""
        return role, company or (default_source or source_suffix or "See apply link")

    return cleaned, (default_source or source_suffix or "See apply link")


def is_relevant_lucknow_fresher(text: str, require_lucknow: bool = True) -> bool:
    lower = text.lower()
    if require_lucknow:
        has_lucknow = "lucknow" in lower or any(area.lower() in lower for area in LUCKNOW_AREAS)
        if not has_lucknow:
            return False
    for pat in EXCLUDE_PATTERNS:
        if pat.search(text):
            return False
    return True


def http_get(url: str) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/rss+xml, application/xml, text/xml, text/html;q=0.9, */*;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
        return resp.read()


def build_google_news_rss_url(query: str) -> str:
    params = urllib.parse.urlencode({"q": query, "hl": "en-IN", "gl": "IN", "ceid": "IN:en"})
    return f"https://news.google.com/rss/search?{params}"


def parse_rss_xml(xml_bytes: bytes, default_category: str = "Auto", source_label: str = "RSS") -> list[Job]:
    jobs: list[Job] = []
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        log(f"Warning: failed to parse RSS XML ({source_label}): {exc}")
        return jobs

    # Support RSS 2.0 (<item>) and Atom (<entry>)
    items = root.findall(".//item")
    is_atom = False
    if not items:
        items = root.findall(".//{http://www.w3.org/2005/Atom}entry")
        is_atom = bool(items)

    for item in items:
        if is_atom:
            title_el = item.find("{http://www.w3.org/2005/Atom}title")
            link_el = item.find("{http://www.w3.org/2005/Atom}link")
            pub_el = item.find("{http://www.w3.org/2005/Atom}updated") or item.find(
                "{http://www.w3.org/2005/Atom}published"
            )
            desc_el = item.find("{http://www.w3.org/2005/Atom}summary") or item.find(
                "{http://www.w3.org/2005/Atom}content"
            )
            raw_link = (link_el.attrib.get("href", "") if link_el is not None else "").strip()
            source_name = source_label
        else:
            title_el = item.find("title")
            link_el = item.find("link")
            pub_el = item.find("pubDate")
            desc_el = item.find("description")
            source_el = item.find("source")
            raw_link = (link_el.text or "").strip() if link_el is not None else ""
            source_name = (source_el.text or "").strip() if source_el is not None else source_label

        raw_title = (title_el.text or "").strip() if title_el is not None else ""
        raw_desc = html.unescape(re.sub(r"<[^>]+>", " ", (desc_el.text or "") if desc_el is not None else ""))
        published = (pub_el.text or "").strip() if pub_el is not None else ""

        if not raw_title or not raw_link:
            continue

        combined = f"{raw_title} {raw_desc}"
        if not is_relevant_lucknow_fresher(combined, require_lucknow=True):
            continue

        category = classify_category(combined, fallback=default_category)
        if not category:
            continue

        role, company = extract_company_from_title(raw_title, default_source=source_name)
        area = extract_area(combined)
        jobs.append(
            Job(
                title=role[:140],
                company=company[:80],
                area=area,
                category=category,
                link=raw_link,
                source=source_name or source_label,
                published=published,
            )
        )
    return jobs


def fetch_rss_jobs() -> list[Job]:
    collected: list[Job] = []
    for category, query in GOOGLE_NEWS_QUERIES + SITE_SCOPED_QUERIES:
        url = build_google_news_rss_url(query)
        try:
            xml_bytes = http_get(url)
            found = parse_rss_xml(xml_bytes, default_category=category, source_label="Google News RSS")
            log(f"RSS [{category}]: {len(found)} matching items")
            collected.extend(found)
        except Exception as exc:
            log(f"Warning: RSS fetch failed for [{category}]: {exc}")

    extra_feeds = [f.strip() for f in os.environ.get("EXTRA_RSS_FEEDS", "").split(",") if f.strip()]
    for feed_url in extra_feeds:
        try:
            xml_bytes = http_get(feed_url)
            found = parse_rss_xml(xml_bytes, default_category="Auto", source_label="Custom RSS")
            log(f"Custom RSS [{feed_url[:40]}...]: {len(found)} matching items")
            collected.extend(found)
        except Exception as exc:
            log(f"Warning: Custom RSS fetch failed ({feed_url}): {exc}")

    return collected


def _decode_mime_words(value: str) -> str:
    if not value:
        return ""
    parts = decode_header(value)
    decoded = []
    for chunk, charset in parts:
        if isinstance(chunk, bytes):
            decoded.append(chunk.decode(charset or "utf-8", errors="replace"))
        else:
            decoded.append(chunk)
    return "".join(decoded)


def _extract_email_bodies(msg: email.message.Message) -> tuple[str, str]:
    html_parts: list[str] = []
    text_parts: list[str] = []
    if msg.is_multipart():
        for part in msg.walk():
            content_type = part.get_content_type()
            disp = str(part.get("Content-Disposition") or "")
            if "attachment" in disp.lower():
                continue
            payload = part.get_payload(decode=True)
            if not payload:
                continue
            charset = part.get_content_charset() or "utf-8"
            decoded = payload.decode(charset, errors="replace")
            if content_type == "text/html":
                html_parts.append(decoded)
            elif content_type == "text/plain":
                text_parts.append(decoded)
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            charset = msg.get_content_charset() or "utf-8"
            decoded = payload.decode(charset, errors="replace")
            if msg.get_content_type() == "text/html":
                html_parts.append(decoded)
            else:
                text_parts.append(decoded)
    return "\n".join(html_parts), "\n".join(text_parts)


def _detect_email_source(sender: str, subject: str) -> str:
    blob = f"{sender} {subject}".lower()
    if "naukri" in blob:
        return "Naukri (Gmail)"
    if "indeed" in blob:
        return "Indeed (Gmail)"
    if "apna" in blob:
        return "Apna (Gmail)"
    return "Gmail Job Alert"


def _is_probable_job_link(url: str, anchor_text: str) -> bool:
    u = url.lower()
    t = anchor_text.lower().strip()
    if any(skip in u for skip in ("unsubscribe", "privacy", "terms", "help", "facebook.com", "twitter.com", "instagram.com", "play.google.com", "apps.apple.com", "linkedin.com/company", "mailto:")):
        return False
    if any(skip in t for skip in ("unsubscribe", "privacy policy", "view in browser", "manage alerts", "settings", "download app", "help center", "contact us")):
        return False
    if len(t) < 6:
        return False
    return any(
        hint in u
        for hint in (
            "naukri.com/job-listings",
            "naukri.com/",
            "indeed.com/viewjob",
            "indeed.com/rc/clk",
            "indeed.com/pagead",
            "apna.co/job",
            "apna.co/",
        )
    )


def parse_alert_email(subject: str, sender: str, html_body: str, text_body: str, date_str: str = "") -> list[Job]:
    source = _detect_email_source(sender, subject)
    jobs: list[Job] = []

    if html_body:
        parser = _AnchorExtractor()
        parser.feed(html_body)
        for href, anchor_text in parser.anchors:
            if not _is_probable_job_link(href, anchor_text):
                continue
            combined = f"{anchor_text} {subject}"
            if not is_relevant_lucknow_fresher(combined, require_lucknow=True):
                continue
            category = classify_category(combined)
            if not category:
                continue
            role, company = extract_company_from_title(anchor_text, default_source=source)
            area = extract_area(combined)
            jobs.append(
                Job(
                    title=role[:140],
                    company=company[:80],
                    area=area,
                    category=category,
                    link=href,
                    source=source,
                    published=date_str,
                )
            )
    elif text_body:
        # Fallback for plain-text alerts
        urls = re.findall(r"https?://[^\s<>\"']+", text_body)
        for href in urls:
            if not _is_probable_job_link(href, subject):
                continue
            combined = f"{subject} {text_body[:400]}"
            if not is_relevant_lucknow_fresher(combined, require_lucknow=True):
                continue
            category = classify_category(combined)
            if not category:
                continue
            role, company = extract_company_from_title(subject, default_source=source)
            area = extract_area(combined)
            jobs.append(
                Job(
                    title=role[:140],
                    company=company[:80],
                    area=area,
                    category=category,
                    link=href,
                    source=source,
                    published=date_str,
                )
            )
            break

    return jobs


def fetch_gmail_imap_jobs() -> list[Job]:
    gmail_user = os.environ.get("GMAIL_USER", "").strip()
    gmail_pass = os.environ.get("GMAIL_APP_PASSWORD", "").strip()
    if not gmail_user or not gmail_pass:
        log("Gmail IMAP skipped (GMAIL_USER / GMAIL_APP_PASSWORD not set).")
        return []

    imap_host = os.environ.get("GMAIL_IMAP_HOST", "imap.gmail.com").strip()
    imap_mailbox = os.environ.get("GMAIL_IMAP_MAILBOX", "INBOX").strip()
    since_date = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=IMAP_LOOKBACK_DAYS)).strftime("%d-%b-%Y")

    collected: list[Job] = []
    mail: imaplib.IMAP4_SSL | None = None
    try:
        mail = imaplib.IMAP4_SSL(imap_host)
        mail.login(gmail_user, gmail_pass)
        mail.select(imap_mailbox, readonly=True)

        # Fetch recent emails from Naukri, Indeed, and Apna
        queries = [
            f'(SINCE "{since_date}" FROM "naukri")',
            f'(SINCE "{since_date}" FROM "indeed")',
            f'(SINCE "{since_date}" FROM "apna")',
        ]
        msg_ids: set[bytes] = set()
        for q in queries:
            status, data = mail.search(None, q)
            if status == "OK" and data and data[0]:
                msg_ids.update(data[0].split())

        log(f"Gmail IMAP: found {len(msg_ids)} recent alert emails from Naukri/Indeed/Apna")
        for mid in sorted(msg_ids)[-25:]:
            status, msg_data = mail.fetch(mid, "(RFC822)")
            if status != "OK" or not msg_data:
                continue
            raw_bytes = b""
            for part in msg_data:
                if isinstance(part, tuple) and isinstance(part[1], (bytes, bytearray)):
                    raw_bytes = bytes(part[1])
                    break
            if not raw_bytes:
                continue
            parsed = email.message_from_bytes(raw_bytes)
            subject = _decode_mime_words(parsed.get("Subject", ""))
            sender = _decode_mime_words(parsed.get("From", ""))
            date_str = parsed.get("Date", "")
            html_body, text_body = _extract_email_bodies(parsed)
            collected.extend(parse_alert_email(subject, sender, html_body, text_body, date_str))
    except Exception as exc:
        log(f"Warning: Gmail IMAP fetch failed: {exc}")
    finally:
        if mail is not None:
            try:
                mail.logout()
            except Exception:
                pass
    return collected


def load_sent_store(path: Path) -> dict:
    if not path.exists():
        return {"updated_at": None, "sent": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("sent"), dict):
            return data
    except Exception as exc:
        log(f"Warning: could not read {path}, starting fresh: {exc}")
    return {"updated_at": None, "sent": {}}


def save_sent_store(path: Path, store: dict) -> None:
    sent_items = store.get("sent", {})
    if len(sent_items) > MAX_STORED_JOBS:
        ordered = sorted(
            sent_items.items(),
            key=lambda kv: kv[1].get("sent_at", ""),
            reverse=True,
        )[:MAX_STORED_JOBS]
        store["sent"] = dict(ordered)
    store["updated_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
    path.write_text(json.dumps(store, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def format_alert_message(job: Job) -> str:
    return (
        f"🆕 New Lucknow Fresher Job\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"📂 Category: {job.category}\n"
        f"💼 Role: {job.title}\n"
        f"🏢 Company: {job.company}\n"
        f"📍 Area: {job.area}\n"
        f"🔎 Source: {job.source}\n"
        f"🔗 Apply: {job.link}"
    )


def send_whatsapp_message(job: Job) -> bool:
    token = os.environ.get("WHATSAPP_TOKEN", "").strip()
    phone_number_id = os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "").strip()
    to_number = os.environ.get("WHATSAPP_TO_NUMBER", "").strip()
    api_version = os.environ.get("WHATSAPP_API_VERSION", "v21.0").strip()
    template_name = os.environ.get("WHATSAPP_TEMPLATE_NAME", "").strip()
    template_lang = os.environ.get("WHATSAPP_TEMPLATE_LANG", "en_US").strip()

    if not (token and phone_number_id and to_number):
        return False

    url = f"https://graph.facebook.com/{api_version}/{phone_number_id}/messages"
    body_text = format_alert_message(job)

    if template_name:
        payload = {
            "messaging_product": "whatsapp",
            "to": to_number,
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": template_lang},
                "components": [
                    {
                        "type": "body",
                        "parameters": [
                            {"type": "text", "text": job.title[:60]},
                            {"type": "text", "text": job.company[:60]},
                            {"type": "text", "text": job.area[:60]},
                            {"type": "text", "text": job.link[:250]},
                        ],
                    }
                ],
            },
        }
    else:
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to_number,
            "type": "text",
            "text": {
                "preview_url": True,
                "body": body_text,
            },
        }

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
            if 200 <= resp.status < 300:
                log(f"WhatsApp sent: {job.title}")
                return True
            log(f"WhatsApp unexpected status {resp.status}")
            return False
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")[:300]
        log(f"WhatsApp failed (HTTP {exc.code}): {err_body}")
        return False
    except Exception as exc:
        log(f"WhatsApp failed: {exc}")
        return False


def send_telegram_message(job: Job) -> bool:
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not (bot_token and chat_id):
        return False

    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": format_alert_message(job),
        "disable_web_page_preview": False,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
            if 200 <= resp.status < 300:
                log(f"Telegram sent: {job.title}")
                return True
            log(f"Telegram unexpected status {resp.status}")
            return False
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")[:300]
        log(f"Telegram failed (HTTP {exc.code}): {err_body}")
        return False
    except Exception as exc:
        log(f"Telegram failed: {exc}")
        return False


def notify_job(job: Job) -> bool:
    """
    Send via WhatsApp Cloud API first, falling back to Telegram Bot API.
    If NOTIFY_BOTH=true, send to both configured channels.
    """
    notify_both = os.environ.get("NOTIFY_BOTH", "false").strip().lower() in {"1", "true", "yes"}
    wa_configured = all(
        os.environ.get(k, "").strip()
        for k in ("WHATSAPP_TOKEN", "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_TO_NUMBER")
    )
    tg_configured = all(
        os.environ.get(k, "").strip() for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")
    )

    if not wa_configured and not tg_configured:
        log("No notification channel configured (set WhatsApp or Telegram secrets).")
        return False

    sent_wa = False
    sent_tg = False

    if wa_configured:
        sent_wa = send_whatsapp_message(job)

    if notify_both or not sent_wa:
        if tg_configured:
            if wa_configured and not sent_wa:
                log("Falling back to Telegram Bot API...")
            sent_tg = send_telegram_message(job)

    return sent_wa or sent_tg


def deduplicate_jobs(jobs: Iterable[Job], sent_map: dict) -> list[Job]:
    seen_now: set[str] = set()
    fresh: list[Job] = []
    for job in jobs:
        jid = job.job_id
        if jid in sent_map or jid in seen_now:
            continue
        seen_now.add(jid)
        fresh.append(job)
    return fresh


def run(dry_run: bool = False) -> int:
    store = load_sent_store(SENT_JOBS_PATH)
    sent_map: dict = store["sent"]

    all_jobs: list[Job] = []
    all_jobs.extend(fetch_rss_jobs())
    all_jobs.extend(fetch_gmail_imap_jobs())

    new_jobs = deduplicate_jobs(all_jobs, sent_map)
    log(f"Fetched {len(all_jobs)} total matching jobs; {len(new_jobs)} are new.")

    if not new_jobs:
        return 0

    to_send = new_jobs[:MAX_ALERTS_PER_RUN]
    if dry_run:
        log(f"DRY RUN: would send {len(to_send)} alerts (cap={MAX_ALERTS_PER_RUN}).")
        for job in to_send:
            print("\n" + format_alert_message(job))
        return 0

    sent_count = 0
    for job in to_send:
        if notify_job(job):
            record = asdict(job)
            record["canonical_link"] = job.canonical_link
            record["sent_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
            sent_map[job.job_id] = record
            sent_count += 1
            time.sleep(1.0)
        else:
            log(f"Skipped marking as sent (delivery failed): {job.title}")

    if sent_count > 0:
        save_sent_store(SENT_JOBS_PATH, store)
        log(f"Saved {sent_count} newly sent job(s) to {SENT_JOBS_PATH}.")
    else:
        log("No notifications were delivered; sent_jobs.json unchanged.")

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Lucknow Fresher Job Alert Bot")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch and print new jobs without sending messages or updating sent_jobs.json",
    )
    args = parser.parse_args()
    return run(dry_run=args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
