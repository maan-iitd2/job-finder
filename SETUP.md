# SETUP (for Claude: follow this top to bottom)

You are setting up this job finder for the person who cloned it. Goal: by the end, `profile.md` and `config.py` describe
*her*, a first run has produced a real report, and she knows how to run it daily. Be brief with her; do the work yourself.
Never apply to jobs, message anyone, or log in anywhere for her. Never ask her to paste secrets into chat.

## 1. Check the machine
- `python --version` (need 3.10+; on Windows try `py --version`; `python3` on Mac/Linux) and `git --version`. If Python is
  missing, tell her to install it from python.org (tick "Add to PATH") and stop until she has.
- `pip install -r requirements.txt`. If `python-jobspy` fails to install, remove that line and carry on: it is optional.
- `python jobs.py --test` must print `ok`. (It checks the code against `config_example.py`, not her settings.)

## 2. Read her CV
Ask for the CV as a file path (PDF/Word) or pasted text. Read it. Don't repeat it back at length.

## 3. Interview her (one message, all questions at once, skip what the CV already answers)
1. Target roles, in her words, and 2–3 titles she would apply to. Anything adjacent she'd take? Anything she'd refuse?
2. Level: internship, entry/new grad, full-time, contract/freelance? Graduation or availability date?
3. Country she lives in, and where she is allowed to work (visa / work authorization). Remote only, or hybrid/on-site too?
   If so, which cities? (The finder is built around remote roles, see step 5.)
4. Company preference: startups, big companies, a domain (fintech, biotech, climate...)? Pay floor?
5. Dealbreakers (unpaid, a certain seniority, a country, sales roles, ...).
6. Universities and past employers (these become "warm" referral links).

## 4. Write `profile.md`
Copy the structure of `profile.example.md`. Use only facts from the CV and her answers: the daily run quotes this file in
messages and résumé bullets. Put her answers in the "Wants / Where they can work / Not eligible / Prefer / Avoid / Warm
links" lines; those are what the daily scoring reads.

## 5. Write `config.py`
`cp config_example.py config.py`, then rewrite it for her. The example is tuned for remote AI/ML roles open to India, so
**every** item below needs a deliberate decision, not a leftover default:
- **Queries** (`DISCOVER_TERMS`, `REMOTIVE_QUERIES`, `HIMALAYAS_QUERIES`, `JOBICY_TAGS`, `JOBSPY_QUERIES`,
  `FRESH_POST_QUERIES`, `LINKEDIN_QUERIES`, `SITE_QUERIES`, `POST_QUERIES`, `REDDIT_QUERIES`, `X_ROLES`): replace the AI
  role words with her roles and synonyms. Keep the operators and quoting style (`"exact phrase"`, `OR`). 3–6 per list.
- **Role filter**: `TITLE_MUST` (a title must match this to count), `GENERIC_ENG` + `AI_TEXT` (generic titles that count only
  when the description is clearly her field; use a never-matching regex like `re.compile(r"(?!x)x")` to switch it off),
  `FOUNDING` (startup-founding titles; set `FOUNDING_POINTS = 0` if irrelevant), `LEVEL_BOOST` + `LEVEL_POINTS` (the
  level words she wants boosted), `TITLE_SKIP` (seniority words to drop: keep `senior|lead|...` for juniors, remove them
  for senior people; keep the data-labeling-gig part).
- **Skills**: `SKILLS` = 25–40 lowercase substrings from her CV and target roles, weight 1–3 (3 = core).
- **Where she can work**: `COUNTRY2`/`COUNTRY3` (ISO codes), `OK_LOC` (her country and region words plus
  worldwide/anywhere/global), `FOREIGN_LOC` (regions she can NOT work in; make sure her own country and its cities are NOT in
  it), `REMOTE_BAD` (phrases like "us only", "must be based in"; add her visa-relevant ones).
- **Student-only lists**: `SIMPLIFY_REPOS` are US internship/new-grad lists. Set the year from her graduation (e.g.
  `Summer2027-Internships`) or `[]` if she is not a student. `SEED_BOARDS`: swap the AI companies for ones in her field, or
  `{}`; discovery finds boards by itself either way.
- **On-site/hybrid**: `keep()` in `jobs.py` drops anything not remote. If she wants specific cities, loosen it locally (accept
  postings whose location matches her cities) and tell her you did. Don't commit that change.
- Keep every variable name from `config_example.py` (jobs.py imports them) and keep `re.I` on the regexes.

## 6. Check the config
Run `python -c "import jobs; print(jobs.COUNTRY2, len(jobs.SKILLS))"` (it must import cleanly). Then make 3 fake postings with
`jobs.job(source, company, title, url, location, text, remote=True)` — one she would want, one in the wrong field, one closed to
her country — and confirm `jobs.keep(...)` is True, False, False. Fix `config.py` until it is. Show her a 6-line summary of what
you set (roles, level, where, skills) and ask once if anything is off.

## 7. First run
`python jobs.py` (run it in the background; expect roughly 10–15 minutes). It imports a list of ~30,000 company job boards but polls
only 1,000 per run, plus boards that matched before, so results from company boards build up over the first weeks. It writes
`shortlist.json` and `jobs.csv`. Mention any `warn` lines.
- X/Twitter posts are optional and need her own free key from weirapp.io. Don't ask for it in chat: tell her to set it as the
  environment variable `WEIR_API_KEY` herself (Windows: `setx WEIR_API_KEY <key>`, then reopen the terminal). Without it the
  X part is skipped with a warning.

## 8. First report
Follow `DAILY_PROMPT.md` once, end to end, so she gets a real `report-YYYY-MM-DD.md`. Summarize the top 3 leads in chat.

## 9. Daily use
Tell her: each day, open this folder in Claude Code and say "run today's jobs" (it follows `DAILY_PROMPT.md`). After applying,
`python jobs.py applied <url>` stops that job from showing again. Offer to schedule it (the Claude Code desktop app's
scheduled tasks, or `/schedule`) with the prompt "In <this folder>, follow DAILY_PROMPT.md". Do that only if she says yes.
`git pull` updates the code safely: `config.py`, `profile.md` and her reports are gitignored.
