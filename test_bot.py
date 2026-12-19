import json, sys, importlib
sys.path.insert(0, ".")
import alert
from pathlib import Path

sent = []
alert.send_telegram = lambda t: (sent.append(t) or True)
alert.SEEN_FILE = Path("/tmp/seen_test.json")
if alert.SEEN_FILE.exists(): alert.SEEN_FILE.unlink()

def job(i, title, loc, **kw):
    d = {"id": f"t:{i}", "title": title, "company": "acme", "location": loc, "url": f"https://x/{i}"}
    d.update(kw); return d

round1 = [
    job(1, "Java Backend Developer", "Bengaluru, India"),
    job(2, "Senior Java Developer", "Bangalore"),          # excluded: senior
    job(3, "Java Developer", "Pune"),                        # excluded: location
    job(4, "Software Engineer - Spring Boot", "Remote | Bengaluru"),
    job(5, "Marketing Manager", "Bangalore"),                # excluded: title
    job(6, "SDE I", "BLR"),
    job(7, "Java Fresher", "", from_rss=True),               # rss, no location
    job(8, "Java Developer", "Bangalore", url=""),           # no url
]
state = {"jobs": round1}
alert.collect = lambda cfg: state["jobs"]

alert.run()
print("RUN1 (first run) ->", sent); assert len(sent) == 1 and "Indexed 4" in sent[0], sent
sent.clear()

alert.run()
print("RUN2 (no change) ->", sent); assert sent == []

state["jobs"] = round1 + [job(9, "Backend Engineer", "Bengaluru"), job(10, "Lead Engineer", "Bengaluru")]
alert.run()
print("RUN3 (1 new)     ->", sent); assert len(sent) == 1 and "Backend Engineer" in sent[0]
sent.clear()

# flood test: 40 new jobs -> 25 sent + 1 summary, rest next run
state["jobs"] += [job(100+i, f"Java Developer {100+i}", "Bengaluru") for i in range(40)]
alert.run(); print("RUN4 flood       ->", len(sent), "msgs, last:", sent[-1]); assert len(sent) == 26
sent.clear(); alert.run(); print("RUN5 leftover    ->", len(sent), "msgs"); assert len(sent) == 15
sent.clear(); alert.run(); assert sent == []

# google redirect unwrap
print(alert.real_url("https://www.google.com/url?rct=j&url=https://in.linkedin.com/jobs/view/123&ct=ga"))

# ---------- mock tests for Ashby, Workable, SmartRecruiters, Recruitee, HN ----------
assert alert.REQUEST_GAP == 0.3
orig_get, orig_gap = alert.requests.get, alert.REQUEST_GAP
alert.REQUEST_GAP = 0

class FakeResp:
    def __init__(self, payload):
        self._payload = payload
    def raise_for_status(self):
        pass
    def json(self):
        return self._payload

ROUTES = {
    "https://api.ashbyhq.com/posting-api/job-board/demo": {
        "jobs": [
            {"id": "1", "title": "Software Engineer I", "location": "Remote", "isRemote": True,
             "secondaryLocations": [{"location": "Bengaluru, India"}], "jobUrl": "https://jobs.ashbyhq.com/demo/1"},
            {"id": "2", "title": "Software Engineer I", "location": "London, UK", "jobUrl": "https://jobs.ashbyhq.com/demo/2"},
            {"id": "3", "title": "Senior Backend Engineer", "location": "Bengaluru, India", "jobUrl": "https://jobs.ashbyhq.com/demo/3"},
        ]
    },
    "https://apply.workable.com/api/v1/widget/accounts/demo": {
        "jobs": [
            {"shortcode": "A1", "title": "Full Stack Developer", "city": "", "state": "", "country": "",
             "telecommuting": True, "locations": [{"city": "Bangalore", "country": "India"}], "url": "https://apply.workable.com/j/A1"},
            {"shortcode": "A2", "title": "Full Stack Developer", "city": "Berlin", "country": "Germany", "url": "https://apply.workable.com/j/A2"},
            {"shortcode": "A3", "title": "Lead Java Engineer", "city": "Bengaluru", "country": "India", "url": "https://apply.workable.com/j/A3"},
        ]
    },
    "https://api.smartrecruiters.com/v1/companies/demo/postings": {
        "totalFound": 3,
        "content": [
            {"id": "S1", "name": "Java Backend Developer", "location": {"city": "Bengaluru", "country": "in", "remote": False}},
            {"id": "S2", "name": "Java Backend Developer", "location": {"city": "Mumbai", "country": "in"}},
            {"id": "S3", "name": "Staff Software Engineer", "location": {"city": "Bangalore", "country": "in"}},
        ],
    },
    "https://demo.recruitee.com/api/offers/": {
        "offers": [
            {"id": 11, "title": "React Developer", "status": "published", "location": "Bengaluru, India", "city": "Bengaluru",
             "careers_url": "https://demo.recruitee.com/o/react"},
            {"id": 12, "title": "React Developer", "status": "published", "location": "Amsterdam",
             "careers_url": "https://demo.recruitee.com/o/react-ams"},
            {"id": 13, "title": "Senior Java Engineer", "status": "published", "location": "Bangalore",
             "careers_url": "https://demo.recruitee.com/o/sr-java"},
            {"id": 14, "title": "React Developer", "status": "published", "location": "Remote",
             "locations": [{"name": "Bengaluru"}], "careers_url": "https://demo.recruitee.com/o/remote-only"},
            {"id": 15, "title": "React Developer (100% Remote)", "status": "published", "location": "Bengaluru",
             "careers_url": "https://demo.recruitee.com/o/100-remote"},
            {"id": 16, "title": "React Developer - Worldwide", "status": "published", "location": "Bengaluru",
             "careers_url": "https://demo.recruitee.com/o/worldwide"},
        ]
    },
    "https://hn.algolia.com/api/v1/search_by_date": {
        "hits": [{"objectID": "999", "title": "Ask HN: Who is hiring? (December 2026)"}]
    },
    "https://hn.algolia.com/api/v1/items/999": {
        "children": [
            {"id": 101, "text": "Acme | Software Engineer | Bangalore, India<p>Stack: Java, Spring Boot, React."},
            {"id": 102, "text": "Beta | Backend Engineer | San Francisco, CA<p>Onsite only."},
            {"id": 103, "text": "Gamma | Senior Backend Engineer | Bangalore<p>Java &amp; Go."},
            {"id": 104, "text": "Delta | Software Engineer | Mumbai, India<p>Remote India only."},
        ]
    },
}

alert.requests.get = lambda url, **kw: FakeResp(ROUTES[url])
cfg_real = json.loads(alert.CONFIG_FILE.read_text())
inc = alert.word_regex(cfg_real["title_include"])
exc = alert.word_regex(cfg_real["title_exclude"])

try:
    for fn, prefix, arg in [
        (alert.fetch_ashby, "ab:", "demo"),
        (alert.fetch_workable, "wk:", "demo"),
        (alert.fetch_smartrecruiters, "sr:", "demo"),
        (alert.fetch_recruitee, "rc:", "demo"),
        (alert.fetch_hn, "hn:", None),
    ]:
        items = list(fn(arg)) if arg else list(fn())
        assert all(j["id"].startswith(prefix) for j in items), (prefix, items)
        kept = [j for j in items if alert.wanted(j, inc, exc)]
        assert len(kept) == 1, f"{fn.__name__} expected 1 kept, got {kept}"
        print(f"OK mock {fn.__name__:20} -> kept={kept[0]['id']} ({kept[0]['title']})")
finally:
    alert.requests.get = orig_get
    alert.REQUEST_GAP = orig_gap

# ---------- underscore boundary, experience filter, and truncation tests ----------
assert not alert.wanted(job(201, "Deputy manager_eAxle", "Bengaluru"), inc, exc)
assert not alert.wanted(job(202, "Deputy manager_eAxle Software", "Bengaluru"), inc, exc)
assert not alert.wanted(job(203, "IN_RBAI_Senior Engineer", "Bengaluru"), inc, exc)
assert not alert.wanted(job(204, "IN_RBAI_Senior Software Engineer", "Bengaluru"), inc, exc)
assert not alert.wanted(job(205, "Software Engineer (5-7 years)", "Bengaluru"), inc, exc)
assert not alert.wanted(job(206, "Software Engineer - 7 to 10 yrs", "Bengaluru"), inc, exc)
assert alert.wanted(job(207, "Software Engineer I", "Bengaluru"), inc, exc)
assert alert.wanted(job(208, "Software Engineer (0-1 years)", "Bengaluru"), inc, exc)
assert alert.wanted(job(209, "Software Engineer (0-2 years)", "Bengaluru"), inc, exc)
assert alert.wanted(job(210, "Python 3 Developer", "Bengaluru"), inc, exc)
assert not alert.wanted(job(211, "Software Engineer 2", "Bengaluru"), inc, exc)
assert not alert.wanted(job(212, "SDE-3", "Bengaluru"), inc, exc)
assert not alert.wanted(job(213, "Developer II", "Bengaluru"), inc, exc)
assert not alert.wanted(job(214, "Software Engineer (3-5)", "Bengaluru"), inc, exc)
assert not alert.wanted(job(215, "Software Engineer [5-8]", "Bengaluru"), inc, exc)
assert not alert.wanted(job(216, "Software Engineer (3 to 5)", "Bengaluru"), inc, exc)
assert not alert.wanted(job(217, "Software Engineer 5+", "Bengaluru"), inc, exc)
assert alert.wanted(job(218, "Software Engineer (0-2)", "Bengaluru"), inc, exc)
assert alert.wanted(job(219, "Backend Engineer (1-3)", "Bengaluru"), inc, exc)

sent.clear()
state["jobs"] = state["jobs"] + [job(301, "Software Engineer I", "Bengaluru " + ("X" * 5000))]
alert.run()
assert len(sent) == 1 and len(sent[0]) < 4000
loc_line = sent[0].splitlines()[1].split(" | ", 1)[1]
assert len(loc_line) == 120, f"expected 120 char location, got {len(loc_line)}"
long_msg = alert.format_msg(job(302, "Software " + ("T" * 4500), "Bengaluru " + ("X" * 5000)))
assert len(long_msg) < 4000

print("ALL TESTS PASSED")
