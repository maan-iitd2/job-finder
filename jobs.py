"""Daily remote job finder (tuned by config.py; defaults AI/ML + founding engineer). No LLM here: fetch -> filter -> keyword rank -> shortlist.json.
Claude scores the shortlist afterwards (see DAILY_PROMPT.md).

  python jobs.py          # fetch and write shortlist.json + jobs.csv
  python jobs.py --test   # self-check of filter/score logic
  python jobs.py applied <url>   # mark a job applied so it never resurfaces

Company coverage grows by itself: every company job board (Ashby, Greenhouse, Lever, Workable, Gem, Rippling, Recruitee,
Breezy, Pinpoint, SmartRecruiters, Teamtailor, Personio, BambooHR, Keka) found via web search is saved
in jobs.db (table boards) and polled daily from then on. YC's full hiring list is refreshed daily too, and open GitHub
lists of ~32,000 company boards are imported weekly and polled on a weekly rotation (daily once a board ever matches).
X posts come from Weir's API (env WEIR_API_KEY), spending its free 5,000 credits/month evenly (table weir).
"""
import collections, csv, html, json, os, re, sqlite3, subprocess, sys, time, urllib.error, urllib.request, urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).parent
DB = HERE / "jobs.db"
# Personal tuning lives in config.py (yours) or config_example.py (defaults; also what --test checks).
import importlib
globals().update({k: v for k, v in vars(importlib.import_module(
    "config" if (HERE / "config.py").exists() and "--test" not in sys.argv else "config_example")).items() if not k.startswith("_")})

# Discovery: web-search each job system for matching postings; the company slug in each hit becomes a board.
ATS_SEARCH = {"ashby": ("jobs.ashbyhq.com", r"jobs\.ashbyhq\.com/([^/?#]+)"),
              "greenhouse": ("job-boards.greenhouse.io", r"(?:job-)?boards\.greenhouse\.io/([^/?#]+)"),
              "lever": ("jobs.lever.co", r"jobs\.lever\.co/([^/?#]+)"),
              "workable": ("apply.workable.com", r"apply\.workable\.com/([^/?#]+)"),
              "gem": ("jobs.gem.com", r"jobs\.gem\.com/([^/?#]+)"),
              "rippling": ("ats.rippling.com", r"ats\.rippling\.com/([^/?#]+)"),
              "recruitee": ("recruitee.com", r"//([a-z0-9-]+)\.recruitee\.com"),
              "breezy": ("breezy.hr", r"//([a-z0-9-]+)\.breezy\.hr"),
              "pinpoint": ("pinpointhq.com", r"//([a-z0-9-]+)\.pinpointhq\.com"),
              "smartrecruiters": ("jobs.smartrecruiters.com", r"jobs\.smartrecruiters\.com/([^/?#]+)"),
              "teamtailor": ("teamtailor.com", r"//([a-z0-9-]+)\.teamtailor\.com"),
              "personio": ("jobs.personio.de", r"//([a-z0-9-]+)\.jobs\.personio\.(?:de|com)"),
              "bamboohr": ("bamboohr.com/careers", r"//([a-z0-9-]+)\.bamboohr\.com"),
              "keka": ("keka.com/careers", r"//([a-z0-9-]+)\.keka\.com")}
# Open, maintained lists of company job boards (ats, slug). Imported weekly; boards over BIG_BOARD open jobs are skipped
# (staffing agencies and large employers, not the small startups we want). ponytail: CSV/JSON column names as of Dec 2026.
BOARD_LISTS = ["https://raw.githubusercontent.com/storesignalhq/ats-job-boards/HEAD/boards.csv",      # ~31,600 boards
               "https://raw.githubusercontent.com/7bshiup/ats-career-boards/HEAD/boards.json",        # 488, live-checked
               "https://raw.githubusercontent.com/gilmetdinov/ats-job-boards/HEAD/data/all.csv"]      # 700 largest
BIG_BOARD = 300
LIST_EVERY_DAYS = 7     # boards from lists are re-checked weekly...
MAX_POLLS = 6000        # ...and at most this many boards are polled per run (hot boards and the never-polled go first)
NOT_SLUG = {"embed", "jobs", "api", "www", "app", "help", "support", "status", "blog"}  # site pages, not companies
YC_MAX_TEAM = 30      # YC companies up to this size get their jobs page checked
YC_EVERY_DAYS = 3     # each YC company is re-checked every N days (spreads ~1000 pages over the week)

FOUNDER = re.compile(r"\b(founder|co-?founder|ceo|cto|chief \w+ officer|founding)\b", re.I)
# LinkedIn marketers, recruiters, job-alert pages and engagement bait. Checked on the poster's headline and the post.
SPAM_POSTER = re.compile(r"recruit|talent acquisition|\bhr\b|human resources|staffing|placement|career (coach|counsel)|job (alert|update)|hiring update|helping .{0,30}(get|land) (jobs|hired)|top voice|influencer|creator|impressions|followers|resume writer", re.I)
AGGREGATOR = re.compile(r"\b\d+\+?\s+(\S+\s+){0,6}(jobs|openings|roles|positions)\b", re.I)  # "25 remote ML jobs I found"
REGION_TAG = re.compile(r"\[(us|usa|uk|eu|ph|canada)\]|\b(us|usa|ph|uk)-based\b|\bremote \((us|usa|uk|eu|u\.s\.)\)|remote - (us|usa|uk)\b|remote in the u\.?s\b|united states \(remote\)", re.I)
# Poster headline missing from the search result -> require the post to read like the company itself hiring.
FIRST_PERSON_HIRING = re.compile(r"\b(we('re| are)( now)? hiring|i'?m hiring|we'?re looking for|join (us|our team)|our (team|startup))\b", re.I)
SPAM_TEXT = re.compile(r"comment ['\"“]?(interested|yes|me)\b|drop your (cv|resume|email)|like (and|&) share|repost (this|for)|follow (me|us) for|link in (the )?comments|telegram|whatsapp|registration fee|training fee|\b\d+\+ (openings|jobs|companies|roles)|multiple companies|top (mncs|companies)|free certificat|referral (link|group)|dm me for (the )?link|hiring alert|earn up to \$|urgently (needed|required|hiring)", re.I)



class RateLimited(Exception):
    """429 after a retry: the board is fine, we were too fast. Not counted as a board failure."""


def get(url, raw=False, timeout=30, tries=2):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 job-finder"})
    for i in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read()
            return body.decode("utf-8", "replace") if raw else json.loads(body)
        except urllib.error.HTTPError as e:
            if e.code == 429 and i == tries - 1:
                raise RateLimited(url) from e
            if e.code not in (429, 500, 502, 503, 504) or i == tries - 1:
                raise
            time.sleep(min(int(e.headers.get("Retry-After") or 5), 30))
        except (urllib.error.URLError, TimeoutError) as e:  # network blip: one retry
            if i == tries - 1:
                raise
            time.sleep(3)


def strip_html(s):
    return html.unescape(re.sub(r"<[^>]+>", " ", s or ""))


def to_date(v):
    """ISO string, epoch seconds, date or None/NaN -> 'YYYY-MM-DD' or ''."""
    if v is None or v == "" or v != v:
        return ""
    if isinstance(v, (int, float)) or str(v).isdigit():
        return str(date.fromtimestamp(int(v)))
    return str(v)[:10]


def job(source, company, title, url, location, text, remote=None, posted=None, poster=""):
    s = lambda v: "" if v is None or v != v else str(v)  # NaN-safe (JobSpy returns pandas NaN)
    return dict(source=source, company=s(company), title=s(title).strip(), url=s(url), location=s(location),
                text=strip_html(s(text))[:4000], remote=remote, posted=to_date(posted), poster=s(poster))


WAIT_BUDGET = [480]  # seconds of rate-limit waiting allowed per run; after that, failing searches are skipped


def reach(*args, tries=3):
    """Run an Agent-Reach command, return its items (public, no login). Paced: the free search backend pauses on bursts.
    ponytail: Windows Application Control blocked agent-reach on 25 Nov 2026 (WinError 4551); nothing calls it now
    except web()'s fallback, and a blocked binary returns [] at once instead of burning the wait budget."""
    for _ in range(tries):
        time.sleep(8)
        try:
            d = json.loads(subprocess.run(["agent-reach", *args], capture_output=True, text=True,
                                          encoding="utf-8", timeout=120).stdout)
        except OSError as e:
            print("warn agent-reach unavailable:", str(e)[:80])
            return []
        except Exception as e:
            d = {"error": {"code": str(e)[:60]}}
        if d.get("ok"):
            return d.get("items", [])
        if (d.get("error") or {}).get("code") == "BAD_INPUT":
            break
        wait = min(max([a.get("retry_after_seconds") or 0 for a in d.get("meta", {}).get("attempts", [])] or [0]) or 60, 180) + 5
        if wait > WAIT_BUDGET[0]:
            break
        WAIT_BUDGET[0] -= wait
        time.sleep(wait)
    print("warn agent-reach", args[:3], (d.get("error") or {}).get("code"))
    return []


def web(query, n=40, timelimit=None):
    """Keyless metasearch (ddgs rotates Bing/Brave/DDG/Google/...): [{title, href, body}]. Falls back to Agent-Reach/Exa."""
    try:
        from ddgs import DDGS  # pip install ddgs
        time.sleep(2)
        return [dict(title=r.get("title"), url=r.get("href"), text=r.get("body")) for r in DDGS().text(query, max_results=n, timelimit=timelimit)]
    except Exception as e:
        print("warn ddgs", query[:50], str(e)[:80])
        return [] if timelimit else reach("web", "search", query, "--limit", str(n))


def linkedin_jobs(keywords, html_page=None):
    """LinkedIn's public (guest, no login) job search: remote, past week, first 25 cards.
    ponytail: rate-limits (429) after a few dozen calls an hour; 4 queries a day is far below that."""
    if html_page is None:
        time.sleep(3)
        try:
            html_page = get("https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?f_WT=2&f_TPR=r604800&"
                            + urllib.parse.urlencode({"keywords": keywords, "location": "Worldwide"}), raw=True)
        except Exception as e:
            print("warn linkedin", keywords, e)
            return []
    out = []
    for card in html_page.split('class="base-card relative')[1:]:
        f = lambda cls: re.sub(r"\s+", " ", strip_html((re.search(cls + r'[^>]*>(.*?)</(?:h\d|a|span|time)>', card, re.S) or [""," "])[1])).strip()
        url = (re.search(r'href="(https://[^"]*/jobs/view/[^"?]+)', card) or [None, ""])[1]
        if url:
            title, company, loc = f("base-search-card__title"), f("base-search-card__subtitle"), f("job-search-card__location")
            out.append(job("linkedin", company, title, url, loc, f"{title} {company} {loc}", None,
                           (re.search(r'datetime="([^"]+)"', card) or [None, None])[1]))
    return out


def weir(path, body=None):
    """Weir API call (GET without body, POST with). Raises urllib.error.HTTPError on 4xx/5xx; failed calls cost nothing."""
    req = urllib.request.Request("https://api.weirapp.io/v1" + path, data=json.dumps(body).encode() if body else None,
                                 method="POST" if body else "GET",
                                 headers={"Authorization": "Bearer " + os.environ["WEIR_API_KEY"],
                                          "Content-Type": "application/json", "User-Agent": "job-finder"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def daily_credits(usage, today):
    """Free credits left / days until they reset (today included). Spends the whole monthly grant evenly: what a day
    leaves unspent rolls into later days, and the last day before the reset spends the rest. Bought credits are never touched."""
    g = usage.get("freeGrant") or {}
    left = min(g.get("remaining") or 0, usage.get("available") or 0)
    reset = date.fromisoformat(g["resetsAt"][:10]) if g.get("resetsAt") else (today.replace(day=28) + timedelta(days=4)).replace(day=1)
    return left // max((reset - today).days, 1)


def x_posts(db, call=None, today=None, budget=None, roles=X_ROLES, template=X_TEMPLATE, days=7, profile="me", resume=True):
    """Hiring posts on X within today's share of Weir's free credits (1 per search + 1 per post returned),
    or within `budget` credits if given (capped by what's left). Round-robin over `roles` one page at a time, so every
    role gets its newest page before any role gets a second. sinceId per query (table weir): no post is paid for twice."""
    if call is None:
        if not os.environ.get("WEIR_API_KEY"):
            print("warn weir: WEIR_API_KEY not set, X skipped")
            return []
        call = weir
    today = today or datetime.now(timezone.utc).date()  # Weir's free credits reset on the 1st, UTC
    try:
        usage = call("/usage")["data"]
        g = usage.get("freeGrant") or {}
        budget = (min(budget, g.get("remaining") or 0, usage.get("available") or 0) if budget
                  else daily_credits(usage, today))
    except Exception as e:
        print("warn weir usage", e)
        return []
    db.execute("create table if not exists weir(query text primary key, since_id text)")
    since = dict(db.execute("select query, since_id from weir")) if resume else {}  # resume=False: re-pull the whole window
    db.execute("create table if not exists x_corpus(url text primary key, profile text, query text, poster text, posted text, text text, spam int, fetched text, label int)")  # label: 1 useful / 0 not, filled by hand later (training data)
    bodies = {}
    for role in roles:
        q = template.format(role)
        b = {"query": q, "onlyOriginal": True, "sort": "latest", "limit": 20}
        b.update({"sinceId": since[q]} if since.get(q) else {"since": f"{today - timedelta(days=days)}T00:00:00Z"})
        bodies[q] = b
    newest, out, spent, waits = {}, [], 0, 0
    while bodies:
        for q, b in list(bodies.items()):
            if budget - spent < 1 + b["limit"]:
                bodies.clear()  # ponytail: under 21 credits left today; they roll over to tomorrow
                break
            if call is weir:
                time.sleep(8)  # free tier: 30 requests/min and a search counts as 2
            try:
                r = call("/x/search", b)
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 503) and waits < 15:
                    waits += 1
                    time.sleep(min(int(e.headers.get("Retry-After") or 20), 60))
                    continue  # retried next round
                print("warn weir", e.code, q[60:110])
                if e.code == 402:  # out of credits
                    bodies.clear()
                    break
                del bodies[q]
                continue
            except Exception as e:
                print("warn weir", e, q[60:110])
                del bodies[q]
                continue
            posts = r.get("data") or []
            spent += 1 + len(posts)
            for p in posts:
                if p.get("retweetedPost"):
                    continue
                a = p.get("author") or {}
                out.append(job("x", a.get("name"), (p.get("text") or "")[:120], p.get("url"), "", p.get("text"), None,
                               p.get("createdAt"), f"{a.get('name', '')} @{a.get('username', '')}"))
                db.execute("insert or ignore into x_corpus values(?,?,?,?,?,?,?,?,NULL)",
                           (p.get("url"), profile, q, out[-1]["poster"], out[-1]["posted"], p.get("text"), int(is_spam(out[-1])), str(date.today())))
                newest[q] = max(newest.get(q, 0), int(p["id"]))
            cursor = (r.get("meta") or {}).get("nextCursor")
            if posts and cursor:
                b["cursor"] = cursor  # same body + cursor = next (older) page
            else:
                del bodies[q]
    # ponytail: if the budget runs out mid-pagination, that query's unfetched older posts are skipped for good
    if resume:
        db.executemany("insert or replace into weir(query, since_id) values(?,?)", [(q, str(i)) for q, i in newest.items()])
    db.commit()
    print(f"weir: {len(out)} X posts, {spent} of {budget} credits budgeted today")
    return out


def poll_board(ats, slug):
    """All open jobs on one company's public job board. Board listings are open by definition, so no date filter."""
    if ats == "ashby":
        return [job("ashby", slug, j["title"], j["jobUrl"], j.get("location"),
                    (j.get("descriptionPlain") or "") + " " + (j.get("employmentType") or ""), j.get("isRemote"))
                for j in get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}")["jobs"]]
    if ats == "greenhouse":
        out = []
        for j in get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true")["jobs"]:
            loc = (j.get("location") or {}).get("name", "")
            out.append(job("greenhouse", slug, j["title"], j["absolute_url"], loc, j.get("content"), "remote" in loc.lower()))
        return out
    if ats == "lever":
        return [job("lever", slug, j["text"], j["hostedUrl"], (j.get("categories") or {}).get("location"),
                    (j.get("descriptionPlain") or "") + " " + ((j.get("categories") or {}).get("commitment") or ""),
                    j.get("workplaceType") == "remote")
                for j in get(f"https://api.lever.co/v0/postings/{slug}?mode=json")]
    if ats == "workable":
        return [job("workable", slug, j["title"], j.get("url"), ", ".join(filter(None, [j.get("city"), j.get("country")])),
                    j.get("description"), bool(j.get("telecommuting")))
                for j in get(f"https://apply.workable.com/api/v1/widget/accounts/{slug}").get("jobs", [])]
    if ats == "yc":
        page = get(f"https://www.ycombinator.com/companies/{slug}/jobs", raw=True)
        m = re.search(r'data-page="([^"]+)"', page)
        posts = json.loads(html.unescape(m.group(1)))["props"].get("jobPostings") or [] if m else []
        return [job("yc", j.get("companyName"), j["title"], "https://www.ycombinator.com" + j["url"], j.get("location"),
                    " ".join(str(j.get(k) or "") for k in ("companyOneLiner", "type", "roleSpecificType", "minExperience",
                                                           "salaryRange", "visa")) + " " + " ".join(j.get("skills") or []),
                    "remote" in (j.get("location") or "").lower() or None)
                for j in posts]
    if ats == "keka":  # the careers page is a shell; its org id unlocks the jobs endpoint
        board = f"https://{slug}.keka.com/careers/"
        org = re.search(r"/ats/documents/([0-9a-f-]{36})/", get(board, raw=True))
        return parse_board(ats, slug, get(f"{board}api/embedjobs/default/active/{org.group(1)}")) if org else []
    try:
        return parse_board(ats, slug, get(ATS_API[ats].format(slug), raw=ats in ("teamtailor", "personio")))
    except urllib.error.HTTPError as e:
        if ats == "personio" and e.code == 404:  # same feed, other domain
            return parse_board(ats, slug, get(f"https://{slug}.jobs.personio.com/xml", raw=True))
        raise


# Public, keyless job-list endpoints (checked live 7 Dec 2026; endpoints cross-checked with storesignalhq/ats-job-boards
# and beancounted/ats-jobs). Not added: Workday (big employers, POST per tenant, 200-job cap), iCIMS, Paylocity.
ATS_API = {"bamboohr": "https://{}.bamboohr.com/careers/list",
           "gem": "https://api.gem.com/job_board/v0/{}/job_posts/",
           "rippling": "https://api.rippling.com/platform/api/ats/v1/board/{}/jobs",
           "recruitee": "https://{}.recruitee.com/api/offers/",
           "breezy": "https://{}.breezy.hr/json",
           "pinpoint": "https://{}.pinpointhq.com/postings.json",
           "smartrecruiters": "https://api.smartrecruiters.com/v1/companies/{}/postings?limit=100",  # ponytail: first 100 only
           "teamtailor": "https://{}.teamtailor.com/jobs.rss",
           "personio": "https://{}.jobs.personio.de/xml"}


def parse_board(ats, slug, d):
    """One ATS response (JSON, or XML text for teamtailor/personio) -> jobs. Split from the fetch so _test can feed samples."""
    tag = lambda x, t: html.unescape((re.search(rf"<{t}>(.*?)</{t}>", x, re.S) or [0, ""])[1])
    if ats == "gem":
        return [job(ats, slug, j["title"], j["absolute_url"], (j.get("location") or {}).get("name"),
                    f"{j.get('content_plain') or ''} {j.get('employment_type') or ''}",
                    j.get("location_type") == "remote" or "remote" in str(j.get("location")).lower()) for j in d]
    if ats == "rippling":  # list has no description: title, team and location only
        return [job(ats, slug, j["name"], j["url"], (j.get("workLocation") or {}).get("label"),
                    f"{j['name']} {(j.get('department') or {}).get('label') or ''}",
                    "remote" in str(j.get("workLocation")).lower()) for j in d]
    if ats == "recruitee":
        return [job(ats, j.get("company_name") or slug, j["title"], j["careers_url"], j.get("location"),
                    f"{j.get('description') or ''} {j.get('requirements') or ''} {j.get('employment_type_code') or ''}",
                    bool(j.get("remote"))) for j in d["offers"]]
    if ats == "breezy":
        return [job(ats, (j.get("company") or {}).get("name") or slug, j["name"], j["url"],
                    (j.get("location") or {}).get("name"), f"{j['name']} {(j.get('type') or {}).get('name') or ''}",
                    bool((j.get("location") or {}).get("is_remote"))) for j in d]
    if ats == "pinpoint":
        return [job(ats, slug, j["title"], j["url"], (j.get("location") or {}).get("name"),
                    f"{j.get('description') or ''} {j.get('skills_knowledge_expertise') or ''} {j.get('employment_type_text') or ''}",
                    j.get("workplace_type") == "remote") for j in d["data"]]
    if ats == "smartrecruiters":  # list has no description; experienceLevel says "internship"/"entry_level"
        return [job(ats, (j.get("company") or {}).get("name") or slug, j["name"],
                    f"https://jobs.smartrecruiters.com/{slug}/{j['id']}", (j.get("location") or {}).get("fullLocation"),
                    " ".join(str((j.get(k) or {}).get("label") or "") for k in ("typeOfEmployment", "experienceLevel", "department")),
                    bool((j.get("location") or {}).get("remote"))) for j in d["content"]]
    if ats == "teamtailor":
        out = []
        for it in re.findall(r"<item>(.*?)</item>", d, re.S):
            out.append(job(ats, slug, tag(it, "title"), tag(it, "link"), ", ".join(re.findall(r"<tt:name>(.*?)</tt:name>", it)),
                           tag(it, "description"), tag(it, "remoteStatus") == "fully"))
        return out
    if ats == "personio":  # XML feed has no description: title, team, schedule
        return [job(ats, tag(p, "subcompany") or slug, tag(p, "name"), tag(p, "applyUrl"), tag(p, "office"),
                    " ".join(tag(p, t) for t in ("name", "department", "schedule", "seniority")),
                    "remote" in (tag(p, "office") + tag(p, "name")).lower())
                for p in re.findall(r"<position>(.*?)</position>", d, re.S)]
    if ats == "bamboohr":  # no description; locationType 0 on-site, 1 remote, 2 hybrid (ponytail: inferred from data)
        return [job(ats, slug, j["jobOpeningName"], f"https://{slug}.bamboohr.com/careers/{j['id']}",
                    ", ".join(filter(None, [(j.get("location") or {}).get("city"), (j.get("location") or {}).get("state"),
                                            (j.get("atsLocation") or {}).get("country")])),
                    f"{j['jobOpeningName']} {j.get('departmentLabel') or ''} {j.get('employmentStatusLabel') or ''}",
                    bool(j.get("isRemote")) or j.get("locationType") == "1") for j in d["result"]]
    if ats == "keka":  # Indian HR suite; no remote flag, so keep() looks for "remote" in the text
        return [job(ats, slug, j["title"], f"https://{slug}.keka.com/careers/jobdetails/{j['id']}",
                    ", ".join(filter(None, (x.get("name") or x.get("city") for x in j.get("jobLocations") or []))),
                    f"{j.get('description') or ''} {' '.join(j.get('skillNames') or [])} {j.get('experience') or ''} years",
                    None, j.get("publishedOn")) for j in d]
    raise ValueError(ats)


# Freelance/contract and curated boards with public data (checked 7 Dec 2026). No feed: Upwork (403 to scripts),
# Toptal and Underdog.io (match you after a one-time sign-up), Welcome to the Jungle/Otta and aijobs.net (browser-only).
AIDEV_PAGES = 40  # 20 jobs a page; its free tier allows 100 requests an hour
SENIOR_LEVEL = {"senior", "lead", "principal", "staff", "director", "executive"}


def next_props(page):
    """A Next.js page's embedded data (Arc, Simplify render their job lists into it)."""
    return json.loads(re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S).group(1))["props"]["pageProps"]


def parse_feed(src, d):
    out = []
    if src == "mercor":  # paid contract/part-time; eligibleLocation lists ISO-3 countries, empty = anywhere
        for x in d["listings"]:
            if x.get("status") != "active" or (x.get("eligibleLocation") and COUNTRY3 not in x["eligibleLocation"]) \
                    or COUNTRY3 in (x.get("ineligibleLocation") or []):
                continue
            pay = f"${x.get('rateMin')}-{x.get('rateMax')}/{x.get('payRateFrequency')}" if x.get("rateMin") else ""
            out.append(job(src, x.get("companyName") or "Mercor", x["title"], f"https://work.mercor.com/jobs/{x['listingId']}",
                           x.get("location"), f"{x.get('description') or ''} {x.get('commitment') or ''} contract {pay} "
                           f"{x.get('hoursPerWeek') or ''}h/wk", x.get("workArrangement") == "remote", x.get("postedAt")))
    elif src == "aidevboard":
        for x in d["jobs"]:
            if x.get("experience_level") in SENIOR_LEVEL or x.get("remote_scope") == "not_remote":
                continue
            out.append(job(src, x.get("company_name"), x["title"], x.get("apply_url") or x.get("url"), x.get("location"),
                           f"{x.get('description') or ''} {x.get('job_type') or ''} {x.get('experience_level') or ''} {x.get('tags') or ''}",
                           True if x.get("remote_scope") in ("global", "restricted") else None, x.get("published_at")))
    elif src == "arc":  # remote-only board; requiredCountries empty = worldwide
        for kind, path in (("arcJobs", "details"), ("externalJobs", "j")):
            for x in d.get(kind) or []:
                rc = x.get("requiredCountries") or []
                if rc and COUNTRY2 not in rc:
                    continue
                out.append(job(src, (x.get("company") or {}).get("name") or "Arc client", x["title"],
                               f"https://arc.dev/remote-jobs/{path}/{x['urlString']}-{x['randomKey']}", "Remote" if rc else "Worldwide",
                               " ".join(str(x.get(k) or "") for k in ("title", "jobType", "jobRole", "positionType", "experienceLevel", "experienceLevels")),
                               True, x.get("postedAt")))
    elif src == "simplify":  # curated lists (AI startups, early-stage, YC)
        for x in d["initialJobHits"]:
            remote = x.get("travel_requirements") == "Remote"
            out.append(job(src, x.get("company_name"), x["title"], f"https://simplify.jobs/p/{x['id']}",
                           ", ".join((x.get("remote_locations") if remote else None) or x.get("locations") or []),
                           " ".join(str(x.get(k) or "") for k in ("title", "functions", "experience_level", "type", "funding_stage", "company_size")),
                           remote, x.get("updated_date")))
    elif src == "simplify_gh":  # internships / new grad; mostly US on-site, keep() keeps the remote ones
        for x in d:
            if x.get("active") and x.get("is_visible", True):
                out.append(job("simplify", x.get("company_name"), x["title"], x["url"], ", ".join(x.get("locations") or []),
                               f"{x['title']} {x.get('category') or ''} {' '.join(x.get('terms') or [])}", None, x.get("date_posted")))
    else:
        raise ValueError(src)
    return out


def extra_sources():
    out = []
    def pull(src, url, wrap=None):
        try:
            out.extend(parse_feed(src, wrap(get(url, raw=True, timeout=120)) if wrap else get(url, timeout=120)))
        except Exception as e:
            print("warn", src, url[-40:], str(e)[:80])
    pull("mercor", "https://aws.api.mercor.com/work/listings-explore-page")
    for c in ARC_CATEGORIES:
        pull("arc", f"https://arc.dev/remote-jobs/{c}", next_props)
    for l in SIMPLIFY_LISTS:
        pull("simplify", f"https://simplify.jobs/l/{l}", next_props)
    for r in SIMPLIFY_REPOS:
        pull("simplify_gh", f"https://raw.githubusercontent.com/SimplifyJobs/{r}/dev/.github/scripts/listings.json")
    for p in range(1, AIDEV_PAGES + 1):
        try:
            d = get(f"https://aidevboard.com/api/v1/jobs?remote=true&per_page=20&page={p}")
        except Exception as e:
            print("warn aidevboard", e); break
        out += parse_feed("aidevboard", d)
        if not d.get("has_next"):
            break
    return out


def discover_boards(db):
    """Grow the boards table: YC hiring list + job-system slugs found via web search."""
    today = str(date.today())
    try:
        yc = get("https://yc-oss.github.io/api/companies/hiring.json")
        live = {c["slug"] for c in yc if c.get("status") == "Active" and (c.get("team_size") or 999) <= YC_MAX_TEAM}
        db.executemany("insert or ignore into boards(ats,slug,first_seen) values('yc',?,?)", [(s, today) for s in live])
        db.execute(f"delete from boards where ats='yc' and slug not in ({','.join('?' * len(live))})", list(live))
    except Exception as e: print("warn yc list", e)
    for ats, (site, rx) in ATS_SEARCH.items():
        for term in DISCOVER_TERMS:
            for it in web(f"site:{site} {term}"):
                m = re.search(rx, it.get("url") or "")
                if m and m.group(1).lower() not in NOT_SLUG:
                    db.execute("insert or ignore into boards(ats,slug,first_seen) values(?,?,?)", (ats, m.group(1), today))
    db.commit()
    last = db.execute("select value from meta where key='lists_imported'").fetchone()
    if not last or date.today() - date.fromisoformat(last[0]) >= timedelta(days=LIST_EVERY_DAYS):
        import_board_lists(db)


def board_rows(text):
    """One open board list (CSV or JSON) -> [(ats, slug, open_jobs)]. Column names differ per list."""
    rows = json.loads(text) if text.lstrip().startswith("[") else list(csv.DictReader(text.splitlines()))
    out = []
    for r in rows:
        ats, slug = (r.get("ats") or r.get("platform") or "").lower(), r.get("slug") or r.get("token")
        n = r.get("open_jobs") or r.get("open_jobs_at_check") or 0
        if ats in ATS_SEARCH and slug:
            out.append((ats, slug.strip(), int(n) if str(n).isdigit() else 0))
    return out


def import_board_lists(db):
    """Weekly: add every small company board from the open lists (re-adding is a no-op; dead ones fail out as usual)."""
    today, added = str(date.today()), 0
    for url in BOARD_LISTS:
        try:
            rows = [(a, s, today) for a, s, n in board_rows(get(url, raw=True, timeout=180)) if n <= BIG_BOARD]
        except Exception as e:
            print("warn board list", url.split("/")[4], e); continue
        before = db.total_changes
        db.executemany("insert or ignore into boards(ats,slug,first_seen,origin) values(?,?,?,'list')", rows)
        added += db.total_changes - before
    db.execute("insert or replace into meta values('lists_imported', ?)", (today,))
    db.commit()
    print(f"board lists: {added} new boards")


def board_interval(ats, origin, hits):
    """Days between polls: boards that ever produced a match daily, YC every 3 days, imported lists weekly."""
    return 1 if hits else YC_EVERY_DAYS if ats == "yc" else LIST_EVERY_DAYS if origin == "list" else 1


def poll_order(rows, today, cap):
    """Due boards, best first: hot, then search-found, then never-polled list boards, then longest-unpolled.
    Within a tier platforms are interleaved (ashby, greenhouse, lever, ashby...) so no single API takes the whole burst."""
    due = [r for r in rows if not r[2] or (today - date.fromisoformat(r[2])).days >= board_interval(r[0], r[3], r[4])]
    nth = collections.Counter()
    def key(r):
        nth[r[0]] += 1
        return (not r[4], r[3] == "list", r[2] is not None, r[2] or "", nth[r[0]])
    return [(a, s) for a, s, *_ in sorted(due, key=key)[:cap]]


def poll_boards(db):
    today = date.today()
    rows = db.execute("select ats, slug, last_polled, origin, hits from boards where fails < 3").fetchall()
    due = poll_order(rows, today, MAX_POLLS)
    jobs, ok, bad, slow = [], [], [], 0
    def one(b):
        try:
            return b, poll_board(*b)
        except RateLimited:
            return b, "slow"
        except Exception:
            return b, None
    with ThreadPoolExecutor(12) as ex:  # ponytail: 12 parallel requests; a 429 leaves the board due for tomorrow
        for b, got in ex.map(one, due):
            if got == "slow":
                slow += 1; continue
            (ok if got is not None else bad).append(b)
            for j in got or []:
                j["board"] = b
            jobs += got or []
    db.executemany("update boards set last_polled=?, fails=0 where ats=? and slug=?", [(str(today), *b) for b in ok])
    db.executemany("update boards set fails=fails+1 where ats=? and slug=?", bad)
    db.commit()
    print(f"boards: {len(rows)} live, polled {len(due)}, failed {len(bad)}, rate-limited {slow}, jobs {len(jobs)}")
    return jobs


def fetch_all(db):
    discover_boards(db)
    jobs = poll_boards(db)
    add = lambda *a, **k: jobs.append(job(*a, **k))
    for q in REMOTIVE_QUERIES:
        try:
            for j in get("https://remotive.com/api/remote-jobs?search=" + urllib.parse.quote(q))["jobs"]:
                add("remotive", j["company_name"], j["title"], j["url"], j.get("candidate_required_location"),
                    j.get("description", "") + " " + j.get("job_type", ""), True, j.get("publication_date"))
        except Exception as e: print("warn remotive", q, e)
    try:
        for j in get("https://remoteok.com/api")[1:]:  # [0] is a legal notice
            add("remoteok", j.get("company"), j.get("position"), j.get("url"), j.get("location"),
                (j.get("description") or "") + " " + " ".join(j.get("tags") or []), True, j.get("date"))
    except Exception as e: print("warn remoteok", e)
    for q in HIMALAYAS_QUERIES:
        for page in (1, 2):
            try:
                for j in get(f"https://himalayas.app/jobs/api/search?q={urllib.parse.quote(q)}&sort=recent&page={page}")["jobs"]:
                    add("himalayas", j.get("companyName"), j.get("title"), j.get("applicationLink") or j.get("guid"),
                        ", ".join(j.get("locationRestrictions") or []) or "Worldwide",
                        f"{j.get('description', '')} {j.get('employmentType', '')} {' '.join(j.get('seniority') or [])}",
                        True, j.get("pubDate"))
            except Exception as e: print("warn himalayas", q, e)
    for t in JOBICY_TAGS:
        try:
            for j in get("https://jobicy.com/api/v2/remote-jobs?count=50&tag=" + urllib.parse.quote(t)).get("jobs", []):
                add("jobicy", j.get("companyName"), j.get("jobTitle"), j.get("url"), j.get("jobGeo"),
                    f"{j.get('jobDescription', '')} {j.get('jobType', '')} {j.get('jobLevel', '')}", True, j.get("pubDate"))
        except Exception as e: print("warn jobicy", t, e)
    try:
        from jobspy import scrape_jobs  # optional: pip install python-jobspy
        for q in JOBSPY_QUERIES:
            try:
                df = scrape_jobs(site_name=["indeed"], search_term=q, is_remote=True, results_wanted=40,
                                 hours_old=24 * 7, verbose=0)
                for r in df.to_dict("records"):
                    add("jobspy-" + str(r.get("site")), r.get("company"), r.get("title"), r.get("job_url"),
                        r.get("location"), r.get("description"), True if r.get("is_remote") is True else None, r.get("date_posted"))
            except Exception as e: print("warn jobspy", q, e)
    except ImportError: print("warn jobspy not installed")
    try:  # latest HN "Who is hiring?" thread; each top-level comment is one posting
        hit = get("https://hn.algolia.com/api/v1/search_by_date?tags=story,author_whoishiring&query=hiring")["hits"]
        story = next(h for h in hit if h["title"].startswith("Ask HN: Who is hiring"))
        for c in get(f"https://hn.algolia.com/api/v1/items/{story['objectID']}")["children"]:
            text = strip_html(c.get("text") or "")
            if text.strip():
                first = text.strip().split("\n")[0][:200]
                add("hn", first.split("|")[0].strip(), first, f"https://news.ycombinator.com/item?id={c['id']}",
                    first, text, "remote" in first.lower() or None)
    except Exception as e: print("warn hn", e)
    for q in LINKEDIN_QUERIES:
        jobs += linkedin_jobs(q)
    for src, q in SITE_QUERIES.items():
        for it in web(q):
            add(src, "", (it.get("title") or "").split(" | ")[0], it.get("url"), "", it.get("text"))
    week_ago = str(date.today() - timedelta(days=7))
    # ponytail: POST_QUERIES used Agent-Reach (blocked since 25 Nov 2026); now ddgs, past week only, so no poster
    # headline: keep()'s FIRST_PERSON_HIRING check and Claude's read-through carry the founder check.
    for q in FRESH_POST_QUERIES + POST_QUERIES:
        for it in web("site:linkedin.com/posts " + q, timelimit="w"):
            if "linkedin.com/posts/" in (it.get("url") or ""):
                add("linkedin_post", "", it.get("title"), it["url"], "", it.get("text"), None, week_ago)  # "within the past week"
    jobs += extra_sources()
    jobs += x_posts(db)
    jobs += reddit_posts()
    return jobs


def reddit_posts(call=None):
    """Reddit via Weir (Reddit 403s direct JSON; ddgs hides post text). ~21 credits a query on top of X's daily share;
    the next day's budget absorbs it. A 503 (Weir's Reddit source down, as on 25 Nov 2026) is free and skips Reddit.
    ponytail: response fields assumed to match /x/search (never seen a 200 yet); check the first live run."""
    if not os.environ.get("WEIR_API_KEY"):
        return []
    out = []
    for q in REDDIT_QUERIES:
        try:
            d = (call or weir)("/reddit/search", {"query": q, "sort": "new", "limit": 20})
        except urllib.error.HTTPError as e:
            print("warn weir reddit", e.code)
            return out
        except Exception as e:
            print("warn weir reddit", e)
            return out
        for p in d.get("data", []):
            a = p.get("author") or {}
            name = a.get("username") or a.get("name") if isinstance(a, dict) else a
            out.append(job("reddit", name, p.get("title") or (p.get("text") or "")[:120], p.get("url") or p.get("permalink"),
                           "", f"{p.get('title') or ''}\n{p.get('text') or p.get('body') or ''}", None, p.get("createdAt"), name))
        if call is None: time.sleep(4.5)  # Weir free tier: 30 req/min, a search counts as 2
    return out


def is_spam(j):
    return bool(SPAM_POSTER.search(j.get("poster", "")) or SPAM_TEXT.search(j["text"]) or AGGREGATOR.search(j["title"]))


def too_old(j, today=None):
    try:
        return (today or date.today()) - date.fromisoformat(j["posted"]) > timedelta(days=MAX_AGE_DAYS)
    except (KeyError, ValueError):
        return False  # ponytail: undated posts pass; Claude flags them as possibly stale


def role_ok(title, body):
    """AI/ML titles, founding-engineer titles, or a generic SWE title whose description is clearly AI work."""
    return bool(TITLE_MUST.search(title) or FOUNDING.search(title) or
                (GENERIC_ENG.search(title) and len({m.lower() for m in AI_TEXT.findall(body)}) >= 2))


POST_SOURCES = ("linkedin_post", "reddit", "x")
LOOSE_LOC_SOURCES = ("linkedin", "hn", "wellfound", "yc_waas") + POST_SOURCES  # location field missing or free text


def keep(j):
    if j["source"] in POST_SOURCES:
        if is_spam(j):
            return False
        if j["source"] == "linkedin_post" and not (FOUNDER.search(j["poster"]) or
                                                   (not j["poster"] and FIRST_PERSON_HIRING.search(j["title"] + " " + j["text"][:1500]))):
            return False  # founders/CEOs/CTOs, or an unknown poster writing as the hiring company
        if j["source"] == "reddit" and (not re.search(r"hiring", j["title"] + j["text"][:300], re.I) or re.search(r"for hire", j["title"], re.I)):
            return False
        if REGION_TAG.search(j["title"] + " " + j["text"][:400]):
            return False
        role = f"{j['title']} {j['text'][:800]}"  # post titles are hooks, the role is in the body
    else:
        role = j["title"]
    mercor_eng = j["source"] == "mercor" and GENERIC_ENG.search(j["title"])  # Mercor gigs are AI-lab work by definition
    if not (role_ok(role, j["text"]) or mercor_eng) or TITLE_SKIP.search(j["title"]) or too_old(j):
        return False
    if REGION_TAG.search(f"{j['title']} {j['location']}"):
        return False
    blob = f"{j['location']} {j['text']}".lower()
    if j["remote"] is False:
        return False
    if j["remote"] is None and not re.search(r"remote|anywhere|worldwide|any part of the world|globally", blob + j["title"].lower()):
        return False
    loc = j["location"].lower()
    if loc and j["source"] not in LOOSE_LOC_SOURCES:
        if not (re.search("remote", loc) or OK_LOC.search(loc)):
            return False
        if FOREIGN_LOC.search(loc) and not OK_LOC.search(loc):
            return False  # "USA, Remote", "Remote - Latam": remote but only inside that region
        # ponytail: location string heuristic; a bare "Remote" can still be US-only, Claude flags it
    return not REMOTE_BAD.search(blob)


def score(j):
    blob = f"{j['title']} {j['text']}".lower()
    s = sum(w for k, w in SKILLS.items() if k in blob)
    if LEVEL_BOOST.search(f"{j['title']} {j['text'][:1500]}"):
        s += LEVEL_POINTS
    if FOUNDING.search(f"{j['title']} {j['text'][:1500]}"):
        s += FOUNDING_POINTS
    return s


CO_SUFFIX = re.compile(r"(gmbh|inc|ltd|llc|corp|pvt|private|limited|technologies|labs|ai|hq)+$")  # on squashed names: "eworgmbh"


def dup_key(j):
    """Same role from two places (Recruitee + Teamtailor, a board + Himalayas): normalized company + title.
    Posts are skipped: their 'title' is the post's opening text and the company is often unknown."""
    if j["source"] in POST_SOURCES or not j.get("company"):
        return None
    norm = lambda s: re.sub(r"[^a-z0-9]+", "", s.lower())
    return "dup:" + CO_SUFFIX.sub("", norm(j["company"])) + "|" + norm(re.sub(r"\(.*?\)", "", j["title"]))


ALWAYS_ON = ("remotive", "remoteok", "himalayas", "jobicy", "hn", "linkedin", "mercor", "arc", "simplify", "aidevboard", "x")


def health(raw, kept):
    """One line per source (fetched/kept) and a warning for any always-on source that returned nothing: a silent break."""
    got, k = collections.Counter(j["source"] for j in raw), collections.Counter(j["source"] for j in kept)
    print("sources:", ", ".join(f"{s} {got[s]}/{k[s]}" for s in sorted(got, key=lambda s: -got[s])))
    for s in ALWAYS_ON:
        if not got[s]:
            print(f"warn source {s}: 0 jobs fetched (blocked, down or changed format?)")


def main():
    db = sqlite3.connect(DB)
    db.execute("create table if not exists jobs(url text primary key, title text, company text, first_seen text, status text default 'new')")
    db.execute("create table if not exists boards(ats text, slug text, first_seen text, last_polled text, fails int default 0, primary key(ats, slug))")
    db.execute("create table if not exists meta(key text primary key, value text)")
    for col in ("origin text", "hits int default 0"):  # added Dec 2026: where a board came from, how often it matched
        try:
            db.execute(f"alter table boards add column {col}")
        except sqlite3.OperationalError:
            pass
    if sys.argv[1:2] == ["applied"]:
        db.execute("update jobs set status='applied' where url=?", (sys.argv[2],)); db.commit(); return
    db.executemany("insert or ignore into boards(ats,slug,first_seen) values(?,?,?)",
                   [(a, s, str(date.today())) for a, slugs in SEED_BOARDS.items() for s in slugs])
    raw = fetch_all(db)
    seen, fresh = set(), []
    for j in raw:  # company boards come first in raw, so a duplicate keeps the direct link, not an aggregator's
        key, dup = j["url"].split("?")[0], dup_key(j)
        if not key or key in seen or dup in seen or not keep(j):
            continue
        seen.update({key, dup} - {None})
        j["score"] = score(j)
        row = db.execute("select status from jobs where url=?", (key,)).fetchone()
        if row and row[0] != "new":
            continue
        j["is_new"] = row is None
        db.execute("insert or ignore into jobs(url,title,company,first_seen) values(?,?,?,?)",
                   (key, j["title"], j["company"], str(date.today())))
        fresh.append(j)
    hot = collections.Counter(tuple(j["board"]) for j in fresh if j.get("board"))
    db.executemany("update boards set hits=hits+? where ats=? and slug=?", [(n, *b) for b, n in hot.items()])
    db.commit()
    health(raw, fresh)
    fresh.sort(key=lambda j: (j["is_new"], j["score"]), reverse=True)
    top = fresh[:60]
    (HERE / "shortlist.json").write_text(json.dumps(top, indent=1, ensure_ascii=False), encoding="utf-8")
    with open(HERE / "jobs.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["score", "new", "source", "company", "title", "poster", "posted", "location", "url"])
        for j in fresh:
            w.writerow([j["score"], j["is_new"], j["source"], j["company"], j["title"], j["poster"], j["posted"], j["location"], j["url"]])
    print(f"fetched {len(raw)}, kept {len(fresh)}, shortlisted {len(top)} -> shortlist.json, jobs.csv")


def _test():
    base = dict(source="remotive", company="x", url="u", location="Worldwide", remote=True, posted="", poster="")
    assert keep({**base, "title": "Machine Learning Engineer Intern", "text": "LLM agents"})
    assert not keep({**base, "title": "Cardiologist - AI Training - Improving AI Trust and Safety", "text": "LLM remote"})
    assert not keep({**base, "title": "AI Security Engineer - North Central region (Remote in the U.S.)", "text": "LLM"})
    assert not keep({**base, "title": "Senior ML Engineer", "text": ""})
    assert not keep({**base, "title": "Frontend Developer", "text": ""})
    assert not keep({**base, "title": "AI Engineer", "location": "USA", "text": ""})
    assert not keep({**base, "title": "AI Engineer", "location": "Remote (US)", "text": ""})
    assert not keep({**base, "title": "AI Engineer", "location": "USA, Remote", "text": ""})
    assert not keep({**base, "title": "AI Engineer", "location": "Remote - Latam", "text": ""})
    assert not keep({**base, "title": "AI Engineer", "location": "San Francisco, CA, US / Remote", "text": ""})
    assert keep({**base, "title": "AI Engineer", "location": "Remote", "text": ""})
    assert keep({**base, "title": "AI Engineer", "location": "Remote - India", "text": ""})
    assert keep({**base, "source": "x", "title": "We're hiring a founding AI engineer", "location": "", "remote": None,
                 "poster": "@acme", "posted": str(date.today()), "text": "We're hiring a founding AI engineer, remote anywhere"})
    assert not keep({**base, "title": "AI Engineer", "text": "Remote, US citizens only"})
    assert not keep({**base, "title": "AI Engineer", "remote": False, "text": ""})
    assert keep({**base, "source": "linkedin", "title": "AI Engineer", "location": "", "remote": None, "text": "fully remote"})
    assert not keep({**base, "source": "linkedin", "title": "AI Engineer", "location": "", "remote": None, "text": "remote. No longer accepting applications"})
    # founding / generic engineering roles
    assert keep({**base, "title": "Founding Engineer", "text": "Build our product from zero"})
    assert keep({**base, "title": "Full-Stack Engineer", "text": "We build AI agents on top of LLMs for clinics"})
    assert not keep({**base, "title": "Full-Stack Engineer", "text": "React, Rails, payments"})
    assert score({"title": "Founding Engineer", "text": ""}) > score({"title": "Software Engineer", "text": ""})
    post = dict(source="linkedin_post", company="Jane", url="u", location="", remote=None, posted=str(date.today()),
                title="We're hiring an AI engineer intern", poster="Co-Founder & CEO @ Acme AI",
                text="Small team building LLM agents. Fully remote, anywhere. DM me.")
    assert keep(post)
    assert not keep({**post, "poster": "Talent Acquisition Specialist | Helping you land jobs"})
    assert not keep({**post, "poster": "AI enthusiast | Top Voice"})  # not a founder
    assert not keep({**post, "text": post["text"] + " Comment 'interested' and I'll DM you"})
    assert not keep({**post, "text": "50+ openings at top MNCs, remote AI roles, join our telegram"})
    assert not keep({**post, "posted": "2025-01-01"})
    assert keep({**post, "poster": "", "text": "We're hiring a part-time AI engineer. Remote."})  # headline unknown
    assert not keep({**post, "poster": "", "title": "AI and entry-level jobs", "text": "AI is replacing entry-level jobs. Remote work thoughts."})
    assert not keep({**post, "poster": "Storyteller | 500K+ impressions"})
    assert not keep({**post, "source": "x", "text": "Hiring Alert! Full Stack AI Engineer urgently needed. Remote."})
    card = ('<li><div class="base-card relative w-full"><a class="base-card__full-link" href="https://in.linkedin.com/jobs/view/'
            'ai-intern-at-acme-123?position=1&amp;x=y"></a><h3 class="base-search-card__title"> AI Intern </h3>'
            '<h4 class="base-search-card__subtitle"><a href="c">Acme</a></h4><span class="job-search-card__location">'
            'India</span><time class="job-search-card__listdate" datetime="2026-11-20">5 days ago</time></div></li>')
    li = linkedin_jobs("x", html_page=card * 2)
    assert len(li) == 2 and li[0]["url"] == "https://in.linkedin.com/jobs/view/ai-intern-at-acme-123", li
    assert (li[0]["title"], li[0]["company"], li[0]["location"], li[0]["posted"]) == ("AI Intern", "Acme", "India", "2026-11-20"), li[0]
    os.environ.setdefault("WEIR_API_KEY", "test")
    rp = reddit_posts(lambda path, body: {"data": [{"title": "[Hiring] AI intern", "text": "remote", "url": "https://reddit.com/r/a/comments/1",
                                                     "createdAt": "2026-11-24T10:00:00Z", "author": {"username": "bob"}}]})
    assert len(rp) == len(REDDIT_QUERIES) and rp[0]["poster"] == "bob" and rp[0]["posted"] == "2026-11-24", rp[0]
    def down(path, body): raise urllib.error.HTTPError("u", 503, "down", {}, None)
    assert reddit_posts(down) == []
    red = {**post, "source": "reddit", "poster": "u/x", "title": "[Hiring] [Remote] AI Engineer Intern"}
    assert keep(red)
    assert not keep({**red, "title": "[For Hire] AI Engineer, remote"})
    assert not keep({**red, "title": "[Hiring] 25 remote machine learning & AI jobs I found this week"})
    assert not keep({**red, "title": "[Hiring] [FullRemote] [US] python, ai jobs"})
    # New ATS parsers, on trimmed copies of real responses (7 Dec 2026); each must yield a remote AI job that keep() takes
    samples = {
        "gem": [{"title": "AI Engineer", "absolute_url": "https://jobs.gem.com/a/1", "content_plain": "LLM agents",
                 "employment_type": "full_time", "location": {"name": "India - Remote"}, "location_type": "remote"}],
        "rippling": [{"name": "AI Engineer", "url": "https://ats.rippling.com/a/jobs/1", "department": {"label": "Eng"},
                      "workLocation": {"label": "Remote (Worldwide)"}}],
        "recruitee": {"offers": [{"title": "AI Engineer", "careers_url": "https://a.recruitee.com/o/x", "location": "Remote job",
                                  "remote": True, "description": "<p>LLM</p>", "company_name": "A"}]},
        "breezy": [{"name": "AI Engineer", "url": "https://a.breezy.hr/p/1", "type": {"name": "Contract"}, "company": {"name": "A"},
                    "location": {"name": "Worldwide", "is_remote": True}}],
        "pinpoint": {"data": [{"title": "AI Engineer", "url": "https://a.pinpointhq.com/en/postings/1", "description": "LLM",
                               "workplace_type": "remote", "location": {"name": "Remote"}}]},
        "smartrecruiters": {"content": [{"id": "7", "name": "AI Engineer", "company": {"name": "A"},
                                         "location": {"fullLocation": "Remote", "remote": True},
                                         "experienceLevel": {"label": "Internship"}}]},
        "teamtailor": "<item><title>AI Engineer</title><description>&lt;p&gt;LLM&lt;/p&gt;</description><link>https://a.teamtailor.com/jobs/1</link>"
                      "<remoteStatus>fully</remoteStatus><tt:locations><tt:location><tt:name>Anywhere</tt:name></tt:location></tt:locations></item>",
        "personio": "<position><subcompany>A</subcompany><office>Remote</office><name>AI Engineer</name>"
                    "<schedule>full-time</schedule><applyUrl>https://a.jobs.personio.de/job/1</applyUrl></position>",
        "bamboohr": {"result": [{"id": "9", "jobOpeningName": "AI Engineer", "departmentLabel": "Eng", "isRemote": None,
                                 "locationType": "1", "location": {"city": None}, "atsLocation": {"country": None}}]}}
    assert set(samples) == set(ATS_API) and set(ATS_API) <= set(ATS_SEARCH)
    for ats, d in samples.items():
        got = parse_board(ats, "a", d)
        assert len(got) == 1 and got[0]["url"].startswith("https://") and got[0]["remote"] is True and keep(got[0]), (ats, got)
    assert parse_board("smartrecruiters", "a", samples["smartrecruiters"])[0]["url"] == "https://jobs.smartrecruiters.com/a/7"
    assert parse_board("teamtailor", "a", samples["teamtailor"])[0]["text"].strip() == "LLM"
    onsite = {"result": [{**samples["bamboohr"]["result"][0], "locationType": "0", "location": {"city": "Austin", "state": "Texas"}}]}
    assert not keep(parse_board("bamboohr", "a", onsite)[0])
    kk = parse_board("keka", "acme", [{"id": 5, "title": "AI Engineer", "description": "Fully remote. LLM agents",
                                       "jobLocations": [{"name": "Remote", "city": "Bengaluru"}], "skillNames": ["Python"],
                                       "experience": "0-2", "publishedOn": str(date.today())}])
    assert kk[0]["url"] == "https://acme.keka.com/careers/jobdetails/5" and kk[0]["location"] == "Remote" and keep(kk[0]), kk
    # Open board lists: CSV and JSON shapes, unknown ATS dropped; polling cadence; cross-source duplicates
    assert board_rows("ats,slug,open_jobs\nashby,acme,12\nworkday,big,9\n") == [("ashby", "acme", 12)]
    assert board_rows('[{"ats": "lever", "slug": "x", "open_jobs_at_check": 3}]') == [("lever", "x", 3)]
    assert board_rows("platform,token,open_jobs\ngreenhouse,gh,700\n") == [("greenhouse", "gh", 700)]
    assert board_interval("ashby", "list", 0) == LIST_EVERY_DAYS and board_interval("ashby", "list", 2) == 1
    assert board_interval("yc", None, 0) == YC_EVERY_DAYS and board_interval("lever", None, 0) == 1
    t = date(2026, 12, 7)
    rows = [("greenhouse", f"g{i}", None, "list", 0) for i in range(3)] + [("ashby", f"a{i}", None, "list", 0) for i in range(3)] + \
           [("lever", "hot", "2026-12-01", "list", 4), ("lever", "fresh", "2026-12-07", None, 0), ("ashby", "srch", "2026-12-06", None, 0)]
    order = poll_order(rows, t, 5)
    assert order[:2] == [("lever", "hot"), ("ashby", "srch")] and [a for a, _ in order[2:]] == ["greenhouse", "ashby", "greenhouse"], order
    a = {**base, "source": "recruitee", "company": "EWOR GmbH", "title": "Agentic AI Co-Founder (100 % remote)"}
    assert dup_key(a) == dup_key({**a, "source": "teamtailor", "company": "eworgmbh", "title": "Agentic AI Co-Founder"})
    assert dup_key(a) != dup_key({**a, "title": "AI Infrastructure Co-Founder"}) and dup_key({**post, "company": "Jane"}) is None
    # Freelance + curated feeds: India-eligible remote AI roles kept, country-locked and senior ones dropped
    mer = lambda **k: {"listingId": "list_1", "title": "LLM Engineer (Contract)", "status": "active", "workArrangement": "remote",
                       "location": "Remote", "rateMin": "60", "rateMax": "80", "payRateFrequency": "hourly", **k}
    got = parse_feed("mercor", {"listings": [mer(), mer(eligibleLocation=["USA"]), mer(eligibleLocation=["IND", "USA"]),
                                             mer(ineligibleLocation=["IND"]), mer(status="paused")]})
    assert len(got) == 2 and got[0]["url"] == "https://work.mercor.com/jobs/list_1" and "$60-80/hourly" in got[0]["text"] and keep(got[0]), got
    got = parse_feed("mercor", {"listings": [mer(title="Software Engineer – Fintech (Paid Expert)"), mer(title="Voice Actor: CX Agent (Dutch)")]})
    assert keep(got[0]) and not keep(got[1]), got
    aid = lambda **k: {"title": "AI Engineer", "company_name": "A", "apply_url": "https://a.co/1", "location": "Remote",
                       "remote_scope": "global", "experience_level": "junior", "description": "LLM", **k}
    got = parse_feed("aidevboard", {"jobs": [aid(), aid(experience_level="senior"), aid(remote_scope="not_remote")]})
    assert len(got) == 1 and got[0]["remote"] is True and keep(got[0]), got
    arcj = lambda **k: {"title": "AI Engineer", "urlString": "acme-ai-engineer", "randomKey": "q1", "company": {"name": "Acme"}, **k}
    got = parse_feed("arc", {"arcJobs": [arcj(requiredCountries=["IN"])], "externalJobs": [arcj(), arcj(requiredCountries=["BR"])]})
    assert [j["url"].split("/remote-jobs/")[1] for j in got] == ["details/acme-ai-engineer-q1", "j/acme-ai-engineer-q1"], got
    assert got[0]["location"] == "Remote" and all(keep(j) for j in got)
    page = '<script id="__NEXT_DATA__" type="application/json">{"props":{"pageProps":{"initialJobHits":[{"id":"p1",' \
           '"title":"Founding AI Engineer","company_name":"A","travel_requirements":"Remote","remote_locations":["Worldwide"],' \
           '"locations":["San Francisco, CA, USA"]}]}}}</script>'
    got = parse_feed("simplify", next_props(page))
    assert got[0]["url"] == "https://simplify.jobs/p/p1" and got[0]["location"] == "Worldwide" and keep(got[0]), got
    gh = lambda **k: {"company_name": "A", "title": "Machine Learning Intern", "url": "https://a.co/j", "active": True,
                      "locations": ["Remote"], "terms": ["Summer 2027"], "date_posted": int(time.time()), **k}
    got = parse_feed("simplify_gh", [gh(), gh(active=False), gh(locations=["New York, NY"])])
    assert len(got) == 2 and keep(got[0]) and not keep(got[1]), got
    hi = score({"title": "LLM Agent Engineer (Contract)", "text": "RAG, LangGraph, MCP, evals, Python"})
    lo = score({"title": "ML Engineer", "text": "computer vision, C++"})
    assert hi > lo + 10, (hi, lo)
    assert to_date(0) == str(date.fromtimestamp(0)) and to_date("2026-10-01T03:00") == "2026-10-01" and to_date(float("nan")) == ""
    assert job("x", None, "t", "u", None, "<b>hi</b>")["text"].strip() == "hi"
    # Weir: free credits spread evenly to the UTC reset, bought credits untouched, no post paid for twice
    u = {"available": 9000, "freeGrant": {"remaining": 300, "resetsAt": "2026-12-01T00:00:00Z"}}
    assert daily_credits(u, date(2026, 11, 29)) == 150 and daily_credits(u, date(2026, 11, 30)) == 300
    assert daily_credits({"available": 40, "freeGrant": {"remaining": 300}}, date(2026, 11, 30)) == 40
    calls = []
    def fake(path, body=None):
        if path == "/usage":
            return {"data": u}
        calls.append(dict(body))
        pg = 2 if body.get("cursor") else 1
        return {"data": [dict(id=str(pg * 100 + i), text="We're hiring a founding AI engineer, remote anywhere",
                              url=f"https://x.com/a/status/{pg * 100 + i}", createdAt="2026-11-28T01:00:00Z",
                              author=dict(name="Ann", username="ann")) for i in range(20)],
                "meta": {"nextCursor": None if body.get("cursor") else "c2"}}
    mem = sqlite3.connect(":memory:")
    got = x_posts(mem, fake, date(2026, 11, 29))  # 150 credits -> 7 searches of 21, all first pages
    assert len(calls) == 7 and len(got) == 140 and not any("cursor" in c or "sinceId" in c for c in calls), calls
    assert got[0]["poster"] == "Ann @ann" and got[0]["posted"] == "2026-11-28" and keep(got[0])
    calls.clear(); x_posts(mem, fake, date(2026, 11, 30))  # 300 credits: 12 first pages, then second pages
    assert calls[0]["sinceId"] == "119" and "since" not in calls[0] and "cursor" in calls[-1] and len(calls) * 21 <= 300
    calls.clear(); x_posts(sqlite3.connect(":memory:"), fake, date(2026, 11, 29), budget=1000, roles=["a", "b"])
    assert len(calls) == 4  # explicit budget, capped by the 300 free credits left; 2 roles x 2 pages, then exhausted
    print("ok")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # job titles carry emoji; the console is cp1252
    if not os.environ.get("WEIR_API_KEY") and os.name == "nt":  # setx saves to the registry; apps started earlier lack it
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                os.environ["WEIR_API_KEY"] = winreg.QueryValueEx(k, "WEIR_API_KEY")[0]
        except OSError:
            pass
    if sys.argv[1:2] == ["search"]:  # referral lookups from DAILY_PROMPT.md: python jobs.py search "<query>"
        for r in web(sys.argv[2], n=15):
            print(f"{r['title']}\n  {r['url']}\n  {(r['text'] or '')[:200]}\n")
    else:
        _test() if sys.argv[1:2] == ["--test"] else main()
