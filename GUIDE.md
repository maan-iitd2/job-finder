# Set up your own job finder: step-by-step guide

This guide is for anyone who wants this tool working for **their own** CV and job search. No coding needed: Claude does the
setup, you answer a few questions. Total time: about 15 minutes of yours, plus a 10–15 minute first search you can walk away from.

---

## What you get

Every day the tool searches company job boards, startup lists, remote-job sites, Hacker News, LinkedIn's public listings and
(optionally) X, throws out spam and jobs you can't take, and Claude ranks what's left against your CV. You get a report with:

- **Founder posts to message**, each with a short draft message.
- **Jobs to apply to**, each with real people at the company you could ask for a referral.
- **Résumé bullets** reworded for the top 3 roles.

It never applies, messages anyone or logs in for you. You stay in control.

---

## Step 1. Install three things (one time)

| What | Where | Note |
|---|---|---|
| **Claude Code** | https://claude.com/claude-code | Desktop app or terminal, either works. Needs a Claude account (Pro or higher). |
| **Python 3.10 or newer** | https://python.org/downloads | Windows: on the first installer screen tick **"Add python.exe to PATH"**. |
| **Git** | https://git-scm.com/downloads | Default options are fine. |

Already have them? Skip ahead.

## Step 2. Get your CV ready

- Use your **latest CV as a PDF or Word file** (`.pdf` or `.docx`). A plain-text paste also works.
- Save it somewhere easy, e.g. `Documents\CV.pdf`.
- Copy its full path:
  - **Windows:** in File Explorer, hold **Shift**, right-click the file, choose **Copy as path**. You get something like
    `"C:\Users\you\Documents\CV.pdf"`.
  - **Mac:** in Finder, right-click the file, hold **Option**, choose **Copy "CV.pdf" as Pathname**.

Your CV stays on your computer. Claude reads it to fill in your profile; it is never uploaded to GitHub.

## Step 3. Make an empty folder and open Claude Code in it

Make a new empty folder, e.g. `Documents\job-finder`.

- **Desktop app:** start a new Code session and pick that folder.
- **Terminal:** open a terminal in that folder and type `claude`.

## Step 4. Paste this message (this is where your CV goes)

Copy the block below, **replace the last line with the path you copied in step 2**, and send it:

```
Clone https://github.com/maan-iitd2/job-finder into this folder, then follow SETUP.md in it to set the tool up for me.
My CV is at: C:\Users\you\Documents\CV.pdf
```

Forgot the CV line? No problem: Claude will ask for it as soon as the tool is installed. You can then give the path, or
paste the CV text straight into the chat.

Claude may ask your permission before running commands or creating files. Allow them: that's the setup.

## Step 5. Answer Claude's questions (about 5 minutes)

After reading your CV, Claude asks only what the CV doesn't already say:

1. **Which roles** you want, and 2–3 job titles you would apply to. Anything you'd refuse?
2. **Level**: internship, entry level / new grad, full-time, contract or freelance? When are you available?
3. **Where you can work**: the country you live in, your visa / work authorization, remote only or also on-site
   (and which cities).
4. **Company preference**: startups or big companies, a domain (fintech, health, climate...), a minimum pay.
5. **Dealbreakers**: unpaid, too senior, a country, sales roles...
6. **Your university and past employers**, so it can spot people who share them (warm referral contacts).

Claude then writes two files only you have: `profile.md` (facts about you) and `config.py` (what to search for and what
to filter out). It shows you a short summary. **Check it and correct anything wrong**: the daily report quotes these facts.

## Step 6. First search (10–15 minutes, hands-off)

Claude starts the first search and then writes your first report, `report-<date>.md`, in the folder. It summarizes the
top 3 leads in the chat. Open the report for the full list.

The tool gets better over the first weeks: every company board that ever has a job for you gets checked daily from then
on, and it explores about 1,000 new company boards a day.

---

## Daily use

1. Open the folder in Claude Code and say: **`run today's jobs`**
2. Read the report. Apply, or message the founders and contacts yourself.
3. After applying to a job, tell Claude "I applied to <link>", or run `python jobs.py applied <link>`. That job won't show
   up again.

Want it every morning without asking? Tell Claude **"schedule this daily"** and it will set up a scheduled task.

## Changing things later

| You want to... | Say to Claude |
|---|---|
| Use a **new CV** | "Update my profile from my new CV at `<path>`" |
| Change roles, cities, level... | "Change my search: I now want ..." |
| Get the latest version of the tool | "Update the tool" (it runs `git pull`; your profile and settings are kept) |

## Optional: posts from X (Twitter)

X posts need a free key from https://weirapp.io. Set it yourself (don't paste keys into chats):
Windows: `setx WEIR_API_KEY your-key` in a terminal, then restart Claude Code. Mac: add
`export WEIR_API_KEY=your-key` to `~/.zshrc`. Without a key, X is simply skipped.

## Good to know

- **Built for remote jobs.** On-site or hybrid in your city works too: say so in step 5 and Claude adjusts it.
- **Not covered:** Naukri, Internshala, Glassdoor, Workday-based big-company career sites, Upwork, Telegram/WhatsApp
  groups. Your logged-in LinkedIn feed isn't read either; the report ends with a link for a 2-minute manual check.
- **Private by design:** your CV, `profile.md`, `config.py`, reports and job database stay on your computer and are
  never committed to GitHub.

## If something goes wrong

| Problem | Fix |
|---|---|
| `python` not found | Reinstall Python with "Add to PATH" ticked, then restart Claude Code. On Windows try `py`. |
| `git` not found | Install Git (step 1), restart Claude Code. |
| A `warn` line about a source | That site changed or is down. The rest still works; ask Claude to look at it if it persists. |
| Report looks off-target | Tell Claude what's wrong ("too many senior roles", "I can't work in the US") and it retunes `config.py`. |
