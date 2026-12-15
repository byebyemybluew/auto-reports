# Automotive Industry Research Reports Tracker

A bilingual (EN/中文) web dashboard that auto-fetches the latest automotive research reports from authoritative sources worldwide, with a focus on China, NEV, Battery, and Auto Export topics.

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
├── fetch_reports.py                # Python crawler script
├── requirements.txt                # Python dependencies
└── .github/
    └── workflows/
        └── fetch-reports.yml       # GitHub Actions config (daily cron)
```

## Data Sources

| Source            | Type                         | Language |
| ----------------- | ---------------------------- | -------- |
| East Money (东方财富) | Securities research reports  | CN       |
| ICCT              | Clean transport publications | EN       |
| McKinsey          | Automotive insights          | EN       |
| Roland Berger     | Press releases               | EN       |
| ACEA              | European auto industry news  | EN       |
| CAAM (中汽协)        | China auto industry data     | CN       |
| Deloitte          | Automotive perspectives      | EN/CN    |

## Adding New Sources

Edit `fetch_reports.py` and add a new crawler function:

```python
def crawl_your_source():
    reports = []
    # your scraping logic here
    return reports
```

Then add it to the `sources` list in `main()`.

## Notes Collaboration

- Notes are stored in browser localStorage (per-device)
- Use **Export Notes** to download all notes as JSON
- Share the JSON file with collaborators
- They use **Import Notes** to load your notes
- For real-time multi-user collaboration, consider adding Supabase (free tier)
