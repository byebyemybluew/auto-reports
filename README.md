# Automotive Industry Research Reports Tracker

A bilingual (EN/中文) web dashboard that auto-fetches the latest automotive research reports from authoritative sources worldwide, with a focus on China, NEV, Battery, and Auto Export topics.

## AI Auto-Summarization (GitHub Copilot)

The crawler uses **GitHub Copilot CLI** to automatically generate bilingual key findings for newly crawled reports. This works with your existing GitHub Copilot subscription — **no third-party API keys needed**.

**Prerequisites:**

- A GitHub Copilot subscription (Individual, Business, or Enterprise)
- For personal repos: GitHub Copilot Individual ($10/month) or free for students/open-source maintainers
- For org repos: Copilot must be enabled in organization settings

**How it works:**

1. The GitHub Actions workflow installs Copilot CLI (`npm install -g @github/copilot`)
2. Authenticates using the built-in `GITHUB_TOKEN` (no manual setup needed)
3. For each new report without key findings, the crawler calls `copilot -p "..."` in non-interactive mode
4. Copilot generates English + Chinese summaries following your specified logic
5. Results are saved to `reports.json` and committed to the repo

**If Copilot is not available:**

- The crawler still runs and fetches reports normally
- New reports will have empty key findings (fill in manually)
- To enable: ensure your GitHub account has a Copilot subscription

## Features

- **Auto-update**: GitHub Actions crawls 7+ sources daily for new reports
- **Bilingual UI**: Full English / Chinese toggle (top-right corner)
- **Time filter**: Last Month / Last 3 Months / All Time (default: Last Month)
- **Topic filter**: Vehicle Industry, NEV+Battery, ICV+ADAS, Customers, Macro Economy
- **Key Findings**: Collapsed by default, click "Expand Details" to read
- **Notes**: Add editable notes to each report (auto-saved to browser localStorage)
- **Export/Import Notes**: Share notes with collaborators via JSON file
- **Clickable links**: Click any report link to open the original PDF/page

## Quick Start (5 Steps, All in Browser)

### Step 1: Create GitHub Account

Go to [github.com](https://github.com) and sign up (free).

### Step 2: Create New Repository

- Click "New repository"
- Name it `auto-reports` (or any name)
- Set to **Public**
- Check "Add a README file"
- Click "Create repository"

### Step 3: Upload Files

Upload these files to the repository root (drag & drop in browser):

- `index.html`
- `reports.json`
- `fetch_reports.py`
- `requirements.txt`

Then create the workflow folder:

- Click "Add file" → "Create new file"
- Type `.github/workflows/fetch-reports.yml` as the filename
- Paste the content from `fetch-reports.yml`
- Click "Commit changes"

### Step 4: Enable GitHub Pages

- Go to repository **Settings** → **Pages**
- Source: select **Deploy from a branch**
- Branch: select **main** → **/(root)**
- Click **Save**

### Step 5: Visit Your Site

Wait 2-3 minutes, then visit:

```
https://YOUR_USERNAME.github.io/auto-reports/
```

That's it! The site auto-updates every day at 09:00 Beijing time.

## Manual Trigger

To run the crawler immediately:

- Go to repository **Actions** tab
- Select "Fetch Reports" workflow
- Click "Run workflow"

## File Structure

```
auto-reports/
├── index.html                      # Web dashboard (bilingual)
├── reports.json                    # Report data (auto-updated by crawler)
├── fetch_reports.py                # Python crawler + Copilot AI summarizer
├── requirements.txt                # Python dependencies
└── .github/
    └── workflows/
        └── fetch-reports.yml       # GitHub Actions config (daily cron + Copilot CLI)
```

## How Daily Discovery Works (4 Channels)

Every day at 09:00 Beijing time the crawler discovers reports through four channels, then merges them (dedup by link, keeps your manual edits):

1. **Copilot Web Search (primary, web-wide)** — Copilot CLI's built-in `web_search` / `web_fetch` tools search the whole web for the latest reports. Results are validated against the authority whitelist and a 45-day window. Uses your Copilot subscription — no third-party API key.
2. **Search engines (supplement)** — DuckDuckGo first, falling back to Bing. 17 keyword queries (CN + EN), including dedicated 杰兰路/LandRoads queries and `site:weibo.com` queries. Results are kept only if the link is on the authority whitelist, looks like a formal report, and has a recent date.
3. **Authority sites (direct)** — Direct crawls of 12 consulting/bank publication pages (BCG, Bain, PwC, EY, KPMG, Accenture, AlixPartners, Oliver Wyman, Goldman Sachs, JPMorgan, Morgan Stanley, UBS).
4. **Fixed sources (stable core)** — East Money, ICCT, McKinsey, Roland Berger, ACEA, CAAM, Deloitte.

All new reports get bilingual Key Findings from Copilot CLI, then `reports.json` is committed.

### Authority whitelist (43 domains)

Search results are accepted **only** from:

- **Consulting**: McKinsey, BCG, Bain, Deloitte, PwC, EY, KPMG, Accenture, Roland Berger, AlixPartners, Oliver Wyman, Arthur D. Little, LEK
- **Banks / investment banks**: Goldman Sachs, JPMorgan, Morgan Stanley, UBS, HSBC, Citi, Bank of America, Barclays, Deutsche Bank, BlackRock, Jefferies, Evercore ISI
- **Securities (CN)**: 东方财富, 中金, 中信, 华泰, 国泰君安, 招商, 广发, 申万宏源, 中信建投, 国信
- **Associations**: ICCT, ACEA, 中汽协, IEA, OICA, 乘联会
- **CN research firms**: 杰兰路 / LandRoads (`landroads.com`)

WeChat official-account articles are accepted **only** when the URL carries a whitelisted `__biz` id (see `WECHAT_BIZ_AUTHORS`), so 杰兰路/LandRoads posts on `mp.weixin.qq.com` are included without opening the door to all WeChat content.

**Third-party reposts**: detailed Weibo reposts (`weibo.com` / `weibo.cn`) of 杰兰路/LandRoads reports are also accepted — but **only** when the article's title or snippet clearly mentions "杰兰路" or "LandRoads" (`authority_for_report()`). Unrelated Weibo posts are never swept in. These carry the source `杰兰路 (LandRoads)` and are exempt from the formal-title heuristic (Weibo titles are written by third-party accounts, not the research firm).

Note: 杰兰路 reports are paid and have no public PDF; the crawler can only capture the article title, link and a Copilot-generated summary — not the report's full text (WeChat blocks automated fetching, and reposts are secondary reproductions). Treat these as leads, not the official report itself.

News articles, press releases, monthly sales briefs and marketing pages are excluded — only formal reports (`report` / `outlook` / `insight` / `白皮书` / `研究报告` etc., or direct PDFs) are kept.

### Tuning discovery

Edit `fetch_reports.py`:

- **Search keywords**: `SEARCH_QUERIES` list
- **Authority domains**: `AUTHORITY_DOMAINS` dict
- **Report keywords**: `REPORT_TITLE_KEYWORDS` / `EXCLUDE_TITLE_KEYWORDS`
- **Direct-crawl sites**: `AUTHORITY_SEED_URLS` list
- **Time window**: `DAYS_BACK` (default 45 days)
- **Add a fixed source**: write a `crawl_xxx()` function and add it to `sources` in `main()`

## Notes Collaboration

- Notes are stored in browser localStorage (per-device)
- Use **Export Notes** to download all notes as JSON
- Share the JSON file with collaborators
- They use **Import Notes** to load your notes
- For real-time multi-user collaboration, consider adding Supabase (free tier)
