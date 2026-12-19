# Bangalore Job Alert Bot

Checks Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Recruitee, Hacker News ("Who is hiring?"), and optional Google Alerts RSS every 30 min (`*/30 * * * *`), keeps only Bangalore jobs with matching titles, and pings you on Telegram.

## Setup (15 min)
1. Telegram: message `@BotFather` -> `/newbot` -> copy `BOT_TOKEN`.
   Send "hi" to your bot, open `https://api.telegram.org/bot<TOKEN>/getUpdates`, copy `chat.id`.
2. Create a PRIVATE GitHub repo and push these files.
3. Repo -> Settings -> Secrets and variables -> Actions -> add: `BOT_TOKEN`, `CHAT_ID`
   (optional `FEED_URLS` = comma-separated Google Alerts RSS URLs).
4. Local check which company slugs work: `python alert.py --check`
   Remove `FAIL` ones or `bangalore=0` ones from `companies.json`.
5. Actions tab -> `bangalore-job-alert` -> Run workflow. First run only indexes existing jobs
   and sends "Bot started". After that you get only NEW jobs (every 30 min via cron `*/30 * * * *`).

## Supported Platforms & How to Find Slugs (URL Patterns)
Add verified slugs under the matching key in `companies.json`:

| Platform | Career Page URL Pattern | Official Public Endpoint Used | Slug Example |
|---|---|---|---|
| **Greenhouse** | `boards.greenhouse.io/<slug>` or `job-boards.greenhouse.io/<slug>` | `boards-api.greenhouse.io/v1/boards/<slug>/jobs` | `"groww"` |
| **Lever** | `jobs.lever.co/<slug>` | `api.lever.co/v0/postings/<slug>?mode=json` | `"cred"` |
| **Ashby** | `jobs.ashbyhq.com/<slug>` | `api.ashbyhq.com/posting-api/job-board/<slug>` | `"tekion"` |
| **Workable** | `apply.workable.com/<slug>` | `apply.workable.com/api/v1/widget/accounts/<slug>` | `"apna"` |
| **SmartRecruiters** | `jobs.smartrecruiters.com/<companyId>` | `api.smartrecruiters.com/v1/companies/<companyId>/postings?country=in` | `"PHONEPELIMITED"` |
| **Recruitee** | `<slug>.recruitee.com` | `https://<slug>.recruitee.com/api/offers/` | `"aftershoot"` |
| **Hacker News** | Monthly `"Ask HN: Who is hiring?"` (`whoishiring`) | `hn.algolia.com/api/v1/search_by_date` & `/items/<id>` | `"hn": true` |

## Tune
Edit `title_include` / `title_exclude` in `companies.json`, or adjust `REQUEST_GAP` (default `0.3` seconds between HTTP requests) in `alert.py`.
See [not_supported.md](not_supported.md) for Bangalore companies using Workday/custom portals to bookmark manually.
