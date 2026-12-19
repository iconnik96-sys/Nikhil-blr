#!/usr/bin/env python3
"""Bangalore job alert bot.

Sources : Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Recruitee,
          Hacker News ("Who is hiring?"), optional Google Alerts RSS feeds
Filter  : Bangalore location + title keywords (editable in companies.json)
Output  : Telegram message per new job
State   : seen.json (so the same job is never sent twice)

Usage:
    python alert.py            # normal run
    python alert.py --check    # test which company slugs actually work
"""
import html
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests

ROOT = Path(__file__).parent
SEEN_FILE = ROOT / "seen.json"
CONFIG_FILE = ROOT / "companies.json"
TIMEOUT = 20
REQUEST_GAP = 0.3
MAX_MESSAGES_PER_RUN = 25
MAX_SEEN = 5000
HEADERS = {"User-Agent": "Mozilla/5.0 (personal job alert bot)"}

BLR = re.compile(r"\b(bengaluru|bangalore|bangaluru|blr)\b", re.I)
HN_LOC = re.compile(r"\b(bengaluru|bangalore|bengalore|blr)\b", re.I)
EXP_RE = re.compile(
    r"(?<![a-z0-9.])(\d+)\s*(?:\+|(?:-|–|—|\bto\b)\s*\d+)\s*(?:years?|yrs?|yr)(?![a-z0-9])",
    re.I,
)
EXP_BARE_RE = re.compile(
    r"[\(\[]\s*(\d{1,2})\s*(?:\+|(?:-|–|—|\bto\b)\s*\d{1,2})\s*[\)\]]"
    r"|(?<![a-z0-9])(?:engineer|developer|sde|swe)\s+(\d{1,2})\+",
    re.I,
)
LEVEL_RE = re.compile(
    r"(?<![a-z0-9])(engineer|developer|sde|swe|sdet)\s*[-–]?\s*(2|3|4|ii|iii|iv)(?![a-z0-9])",
    re.I,
)
_last_req = 0.0


def log(msg):
    print(msg, flush=True)


def word_regex(words):
    if not words:
        return None
    parts = [r"(?<![a-z0-9])" + re.escape(w.lower()) + r"(?![a-z0-9])" for w in words]
    return re.compile("|".join(parts), re.I)


def join_parts(parts):
    return " | ".join(dict.fromkeys(str(p).strip() for p in parts if p and str(p).strip()))


def get_json(url, params=None):
    global _last_req
    wait = REQUEST_GAP - (time.monotonic() - _last_req)
    if wait > 0:
        time.sleep(wait)
    r = requests.get(url, params=params, headers=HEADERS, timeout=TIMEOUT)
    _last_req = time.monotonic()
    r.raise_for_status()
    return r.json()


# ---------- sources ----------
def fetch_greenhouse(slug):
    data = get_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs")
    for j in data.get("jobs", []):
        yield {
            "id": f"gh:{slug}:{j['id']}",
            "title": j.get("title", ""),
            "company": slug,
            "location": (j.get("location") or {}).get("name", ""),
            "url": j.get("absolute_url", ""),
        }


def fetch_lever(slug):
    data = get_json(f"https://api.lever.co/v0/postings/{slug}?mode=json")
    for p in data:
        cats = p.get("categories") or {}
        loc = cats.get("location") or ""
        extra = p.get("allLocations") or []
        yield {
            "id": f"lv:{slug}:{p['id']}",
            "title": p.get("text", ""),
            "company": slug,
            "location": join_parts([loc] + list(extra)),
            "url": p.get("hostedUrl", ""),
        }


def _ashby_addr(addr):
    pa = (addr or {}).get("postalAddress") or {}
    return [pa.get("addressLocality"), pa.get("addressRegion"), pa.get("addressCountry")]


def fetch_ashby(slug):
    data = get_json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}")
    for j in data.get("jobs", []):
        if j.get("isListed") is False:
            continue
        parts = [j.get("location"), j.get("workplaceType")] + _ashby_addr(j.get("address"))
        if j.get("isRemote"):
            parts.append("Remote")
        for sec in j.get("secondaryLocations") or []:
            parts.append(sec.get("location"))
            parts.extend(_ashby_addr(sec.get("address")))
        yield {
            "id": f"ab:{slug}:{j['id']}",
            "title": j.get("title", ""),
            "company": slug,
            "location": join_parts(parts),
            "url": j.get("jobUrl") or j.get("applyUrl") or "",
        }


def fetch_workable(slug):
    data = get_json(f"https://apply.workable.com/api/v1/widget/accounts/{slug}")
    for j in data.get("jobs", []):
        jid = j.get("shortcode") or j.get("id")
        parts = [j.get("city"), j.get("state"), j.get("country"), j.get("workplace_type")]
        loc = j.get("location")
        if isinstance(loc, dict):
            parts.extend([loc.get("location_str"), loc.get("city"), loc.get("state"), loc.get("country")])
        elif loc:
            parts.append(loc)
        for item in j.get("locations") or []:
            parts.extend([item.get("city"), item.get("region"), item.get("state"), item.get("country")])
        if j.get("telecommuting") or j.get("remote"):
            parts.append("Remote")
        yield {
            "id": f"wk:{slug}:{jid}",
            "title": j.get("title", ""),
            "company": slug,
            "location": join_parts(parts),
            "url": j.get("url") or j.get("shortlink") or j.get("application_url") or "",
        }


def fetch_smartrecruiters(slug):
    offset, limit = 0, 100
    while True:
        data = get_json(
            f"https://api.smartrecruiters.com/v1/companies/{slug}/postings",
            params={"country": "in", "limit": limit, "offset": offset},
        )
        content = data.get("content") or []
        for p in content:
            loc = p.get("location") or {}
            parts = [loc.get("city"), loc.get("region"), loc.get("country"), loc.get("address"), loc.get("fullLocation")]
            if loc.get("remote"):
                parts.append("Remote")
            if loc.get("hybrid"):
                parts.append("Hybrid")
            yield {
                "id": f"sr:{slug}:{p['id']}",
                "title": p.get("name", ""),
                "company": slug,
                "location": join_parts(parts),
                "url": p.get("postingUrl") or f"https://jobs.smartrecruiters.com/{slug}/{p['id']}",
            }
        offset += len(content)
        if not content or offset >= (data.get("totalFound") or 0):
            break


def fetch_recruitee(slug):
    data = get_json(f"https://{slug}.recruitee.com/api/offers/")
    offers = data.get("offers", []) if isinstance(data, dict) else data
    for o in offers:
        if o.get("status") and o.get("status") != "published":
            continue
        title = o.get("title", "")
        if re.search(r"100%\s*remote|worldwide", title, re.I):
            continue
        primary = join_parts([o.get("location"), o.get("city")])
        if not BLR.search(primary):
            continue
        parts = [o.get("location"), o.get("city"), o.get("state_name"), o.get("country")]
        if o.get("remote"):
            parts.append("Remote")
        if o.get("hybrid"):
            parts.append("Hybrid")
        url = o.get("careers_url") or o.get("url") or o.get("careers_apply_url") or o.get("apply_url") or ""
        if not url and o.get("slug"):
            url = f"https://{slug}.recruitee.com/o/{o['slug']}"
        yield {
            "id": f"rc:{slug}:{o['id']}",
            "title": title,
            "company": slug,
            "location": join_parts(parts),
            "url": url,
        }


def fetch_hn(_=None):
    search = get_json(
        "https://hn.algolia.com/api/v1/search_by_date",
        params={"tags": "story,author_whoishiring", "query": "Who is hiring"},
    )
    sid = next(
        (h["objectID"] for h in search.get("hits", []) if "who is hiring" in (h.get("title") or "").lower()),
        None,
    )
    if not sid:
        return
    thread = get_json(f"https://hn.algolia.com/api/v1/items/{sid}")
    for c in thread.get("children") or []:
        raw = c.get("text") or ""
        if not raw:
            continue
        plain = html.unescape(re.sub(r"<p>", "\n", raw))
        plain = re.sub(r"<[^>]+>", " ", plain)
        plain = re.sub(r"[ \t]+", " ", plain).strip()
        if not HN_LOC.search(plain):
            continue
        first_line = next((ln.strip() for ln in plain.splitlines() if ln.strip()), "")
        company = first_line.split("|", 1)[0].strip()[:60] if "|" in first_line else "Hacker News"
        cid = c["id"]
        yield {
            "id": f"hn:{cid}",
            "title": first_line[:180],
            "company": company,
            "location": "Bangalore (HN)",
            "url": f"https://news.ycombinator.com/item?id={cid}",
            "from_hn": True,
            "search_text": plain,
        }


def real_url(link):
    """Google Alerts wraps links as google.com/url?...&url=REAL"""
    q = parse_qs(urlparse(link).query)
    return q.get("url", [link])[0]


def fetch_rss(feed_url):
    import feedparser  # imported here so --check works without it

    for e in feedparser.parse(feed_url).entries:
        link = real_url(e.get("link", ""))
        title = re.sub(r"<.*?>", "", e.get("title", ""))
        yield {
            "id": f"rss:{link}",
            "title": title,
            "company": urlparse(link).netloc,
            "location": "",  # unknown; the alert query already says bangalore
            "url": link,
            "from_rss": True,
        }


# ---------- filtering ----------
def wanted(job, include_re, exclude_re):
    if not job["url"]:
        return False
    if not (job.get("from_rss") or job.get("from_hn")) and not BLR.search(job["location"]):
        return False
    title = job["title"]
    if exclude_re and exclude_re.search(title):
        return False
    if LEVEL_RE.search(title):
        return False
    if any(int(g) >= 3 for rx in (EXP_RE, EXP_BARE_RE) for m in rx.finditer(title) for g in m.groups() if g):
        return False
    if include_re and not include_re.search(job.get("search_text", title)):
        return False
    return True


def format_msg(j):
    loc = (j["location"] or "Bangalore (via search)")[:120]
    msg = f"NEW: {j['title']}\n{j['company']} | {loc}\n{j['url']}"
    return msg[:3999]


# ---------- telegram ----------
def send_telegram(text):
    token = os.environ.get("BOT_TOKEN")
    chat = os.environ.get("CHAT_ID")
    if not token or not chat:
        log(f"[dry-run, no BOT_TOKEN/CHAT_ID] {text}")
        return True
    text = text[:3999]
    r = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data={"chat_id": chat, "text": text, "disable_web_page_preview": "true"},
        timeout=TIMEOUT,
    )
    if not r.ok:
        log(f"Telegram error {r.status_code}: {r.text[:200]}")
    return r.ok


# ---------- state ----------
def load_seen():
    if SEEN_FILE.exists():
        return json.loads(SEEN_FILE.read_text()), True
    return [], False


def save_seen(seen):
    SEEN_FILE.write_text(json.dumps(seen[-MAX_SEEN:], indent=0))


# ---------- main ----------
ATS_SOURCES = (
    ("greenhouse", fetch_greenhouse),
    ("lever", fetch_lever),
    ("ashby", fetch_ashby),
    ("workable", fetch_workable),
    ("smartrecruiters", fetch_smartrecruiters),
    ("recruitee", fetch_recruitee),
)


def collect(cfg):
    jobs = []
    sources = [(fn, s) for key, fn in ATS_SOURCES for s in cfg.get(key, [])]
    if cfg.get("hn"):
        sources.append((fetch_hn, "whoishiring"))
    sources += [
        (fetch_rss, u)
        for u in [x for x in os.environ.get("FEED_URLS", "").split(",") if x.strip()]
        + cfg.get("rss", [])
    ]
    for fn, arg in sources:
        try:
            jobs.extend(fn(arg))
        except Exception as ex:  # one broken source must not kill the run
            log(f"WARN {fn.__name__}({arg}): {ex}")
    return jobs


def run():
    cfg = json.loads(CONFIG_FILE.read_text())
    include_re = word_regex(cfg.get("title_include", []))
    exclude_re = word_regex(cfg.get("title_exclude", []))

    seen, existed = load_seen()
    seen_set = set(seen)
    jobs = collect(cfg)
    matches = [j for j in jobs if wanted(j, include_re, exclude_re)]
    new = [j for j in matches if j["id"] not in seen_set]
    log(f"fetched={len(jobs)} matched={len(matches)} new={len(new)}")

    if not existed:
        # first run: remember everything silently, otherwise you get hundreds of pings
        save_seen([j["id"] for j in matches])
        send_telegram(f"Bot started. Indexed {len(matches)} existing Bangalore jobs. "
                      "From now on you only get NEW ones.")
        return

    sent = 0
    for j in new:
        if sent >= MAX_MESSAGES_PER_RUN:
            break
        ok = send_telegram(format_msg(j))
        if ok:
            seen.append(j["id"])
            sent += 1
    left = len(new) - sent
    if left > 0:
        send_telegram(f"+{left} more new jobs, will send next run.")
    save_seen(seen)


def check():
    cfg = json.loads(CONFIG_FILE.read_text())
    for kind, fn in ATS_SOURCES:
        for slug in cfg.get(kind, []):
            try:
                jobs = list(fn(slug))
                blr = sum(1 for j in jobs if BLR.search(j["location"]))
                log(f"OK    {kind:15} {slug:32} total={len(jobs)} bangalore={blr}")
            except Exception as ex:
                log(f"FAIL  {kind:15} {slug:32} {ex}")
    if cfg.get("hn"):
        try:
            jobs = list(fetch_hn())
            blr = sum(1 for j in jobs if BLR.search(j["location"]))
            log(f"OK    {'hn':15} {'whoishiring':32} india_or_blr={len(jobs)} bangalore={blr}")
        except Exception as ex:
            log(f"FAIL  {'hn':15} {'whoishiring':32} {ex}")


if __name__ == "__main__":
    check() if "--check" in sys.argv else run()
