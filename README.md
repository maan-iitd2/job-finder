# Job finder

Every day it checks the company job boards that have matched you before, explores about 1,000 new ones, and searches startup lists, freelance boards, Hacker News, LinkedIn's public listings
and (optionally) X for roles that match **you**, throws out spam and roles you can't take, and has Claude rank what's left
against your CV. You get a report with: founder posts to message (with a draft note), jobs to apply to (with people to ask
for a referral), and résumé bullets tuned to the top roles. It never applies or messages anyone for you. It learns: a company board that ever produced a match gets checked daily from then on.

## Set it up (about 10 minutes of your time)

You need [Claude Code](https://claude.com/claude-code), [Python 3.10+](https://python.org) and git. Open Claude Code in an
empty folder and paste this:

```
Clone https://github.com/maan-iitd2/job-finder into this folder, then follow SETUP.md in it to set the tool up for me.
My CV is at: <path to your CV file>
```

New to this? Read the step-by-step guide (where to put your CV, what you will be asked): https://github.com/maan-iitd2/job-finder/blob/setup-guide/GUIDE.md

Claude installs the dependencies, reads your CV, asks you a few questions (target roles, level, country and work
authorization, remote or on-site, dealbreakers), writes your profile and tuning, runs the first search and gives you your
first report. After that, open the folder and say "run today's jobs".

## What's where

| File | What it is |
|---|---|
| `jobs.py` | The searcher: fetch, filter, rank. Shared code, no personal data. |
| `config_example.py` | All the tuning (queries, role/location filters, skill weights). Setup copies it to `config.py` and rewrites it for you. |
| `profile.example.md` | Template for `profile.md`, the facts the daily scoring reads. |
| `DAILY_PROMPT.md` | What Claude does each day with the search results. |
| `SETUP.md` | The setup script Claude follows. |

## Good to know

- Everything runs on your computer. `profile.md`, `config.py`, your job database and reports are gitignored and stay local.
- Built for **remote** roles. On-site/hybrid in your city works after a small local edit (SETUP.md step 5).
- Public sources only, no logins. Some sources break when sites change: the daily run prints a `warn` line and carries on.
- X posts are optional and need your own free [Weir](https://weirapp.io) key in the `WEIR_API_KEY` environment variable.
- Update later with `git pull`.
