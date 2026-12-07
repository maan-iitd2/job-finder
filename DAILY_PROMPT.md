Daily job-finder run. Work in this folder. Python is `python` (or `py`/`python3`, whichever works here).

1. Run `python jobs.py`. It prints one `sources:` line and `warn` lines for anything that broke; mention broken sources in the report.
   If `WEIR_API_KEY` is set, its `weir:` line says how many of today's free X credits were spent.
2. Read `profile.md` and `shortlist.json`.
3. For every shortlisted job decide, from its text only (never invent facts):
   - eligible: can this candidate take it? Check the profile's "Where they can work" and "Not eligible" lines
     (work authorization, country/city, remote or on-site) and that the posting is still open.
   - fit 1–10 against the profile's "Wants" and CV, 1-line why, red flags (unpaid, very low pay, wrong seniority, stale, undated).
     Apply the profile's "Prefer" and "Avoid" lines when ranking.
   - For `linkedin_post`, `reddit` and `x` items, also judge the poster. Keep only a founder/CEO/CTO or team member hiring
     for their OWN company. Skip as spam: recruiters, agencies, job-alert pages, "career coaches", posts listing roles at
     several companies, engagement bait ("comment interested", "repost"), anything asking for a fee, or moving the chat to
     Telegram/WhatsApp. High pay from an auto-generated username (Word_Word1234) and no company name: "likely scam".
3b. Referral contacts, for every eligible job listing (not founder posts: those already name the person to message).
   - First check `referrals.json` (company → {checked, people}); create it as `{}` if missing. Reuse an entry checked within
     30 days; otherwise look the company up and save the result there (also companies where nobody was found, `people: []`).
   - Look up with the WebSearch tool (fallback: `python jobs.py search "<query>"`), 2–4 searches per company, e.g.
     `"<company>" founder OR cofounder OR CTO`, `site:linkedin.com/in "<company>" "<her university>"`,
     `site:linkedin.com/in "<company>" "<a past employer from the profile>"`. Skip companies over ~500 people: just give the
     LinkedIn link below.
   - Keep only real, named people the search shows working there now. Per person: name, role, profile URL if found, and a
     `warm` tag naming the shared link with the profile's "Warm links" list (university, past employers). No shared link =
     cold (still listed). Never guess a person's school or employer; if a source is shaky, say so.
   - `reach` = number of people found. Also build a LinkedIn link so she can see her own 1st/2nd-degree connections there:
     `https://www.linkedin.com/search/results/people/?keywords=<company, url-encoded>&network=%5B%22F%22%2C%22S%22%5D`
4. Write `report-YYYY-MM-DD.md` with two sections:
   - **Founder posts (message these)**: eligible linkedin_post/reddit/x items sorted by fit: fit, founder name + headline,
     company, role, posted date, why, link. For each, draft a 3-line message she can edit: one line on what they build, one
     concrete matching fact from profile.md, one ask (e.g. an internship, a trial project, a call).
   - **Job listings (apply)**: the other eligible jobs sorted by `reach` (most people to contact first), then warm count, then
     fit (fit, company, role, pay if stated, why, link). Under each, "Referral contacts (<reach>)": warm people first,
     `Name, role (warm: <link>), url`, then the LinkedIn network link. For the top 3, add 3 résumé bullets reordered/reworded
     from profile.md, and a connection note (under 200 characters, LinkedIn's free-account limit) to the first contact: who
     she is, one matching fact, the role, ask to connect.
   - Then a short "Skipped" list with one reason each (call out spam/marketer posts as such).
   - End with a LinkedIn link for her 2-minute manual check of today's posts (she is logged in, in her own browser), built
     from the profile's target-role keywords:
     `https://www.linkedin.com/search/results/content/?keywords=<url-encoded: "hiring" AND ("role 1" OR "role 2") AND remote>&datePosted=%22past-24h%22&sortBy=%22date_posted%22`
   Only use facts already in profile.md.
5. Do NOT apply, send messages or connection requests to anyone, log in, or fill any forms. She applies or messages;
   afterwards she runs `python jobs.py applied <url>` so the job never resurfaces.
6. Finish with a 5-line summary in chat: counts, the top 3 leads, any broken source. The report file is the deliverable.
