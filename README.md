# Dateline: static news site, refreshed on a schedule

How it works: every 30 minutes a GitHub Actions job runs `scripts/fetch_news.py`, which reads the feeds in
`feeds.json`, tags country and topic, merges near-duplicate headlines, and writes `data/news.json`.
The job then publishes `index.html` + that JSON to GitHub Pages. There is no server or database.

## One-time setup (about 20 minutes)
1. Create a free GitHub account, then a new **public** repository (e.g. `dateline`).
2. Upload the files so that `index.html`, `feeds.json`, `data`, `scripts` and `.github` sit at the **top level** of the
   repository (not inside an extra `news-site` folder, or GitHub won't find the workflow). `.github` is a hidden folder: on a
   Mac press Cmd+Shift+. in Finder to see it. If it won't upload, create `.github/workflows/refresh.yml` on github.com with
   "Add file > Create new file" (typing the slashes in the name box makes the folders) and paste the file's contents in.
   Upload everything in this folder to the repository (the `.github` folder included; on github.com use
   "Add file > Upload files" and drag the folder contents in, or use GitHub Desktop).
3. In the repository go to **Settings > Pages** and set **Source** to **GitHub Actions**.
4. Open the **Actions** tab. If asked, enable workflows. Pick "Refresh news and deploy" and click **Run workflow**.
5. When it finishes (about a minute), your site URL appears in Settings > Pages and on the deploy job.

After that it refreshes itself. If a run fails, check the Actions tab: failed feeds are listed as `WARN` lines.
If too few articles come back, the job stops and the previous version of the site stays live.

## Before you go public: check these
- Edit `UA` at the top of `scripts/fetch_news.py` to include your real contact email.
- Check every URL in `feeds.json` opens in a browser and still returns RSS/XML. Feed addresses change.
- Read each publisher's terms for RSS use. The site shows only headline, a short snippet and a link back.
- GitHub's free-tier rules for scheduled workflows and Pages limits change; confirm the current ones.
  Scheduled runs can be late, and GitHub may pause schedules on repositories with no activity for a long time.

## The map
The workflow downloads country borders (Natural Earth 1:50m, public domain, via the `world-atlas` package on jsDelivr)
into `data/world.json` on every run, and `index.html` draws them. Click any country to zoom to its continent, then click
a highlighted country to see its headlines. If the download fails, the site falls back to the simple continent shapes.
The version number in the workflow's `curl` line is pinned on purpose; check it still exists when you set up.
Countries without headlines yet show a short message when clicked. Russia is grouped with Europe, and France includes
French Guiana, because the data treats each as one country.

**Previewing the map on your own computer:** double-click `index.html`. The map downloads the borders straight from the
internet when `data/world.json` isn't there. The headlines won't load that way (browsers block it), but the map will.

## Stats panel (World Bank, IMF and REST Countries data)
`scripts/fetch_stats.py` builds `data/stats.json` from three free public APIs that need no key:
1. **World Bank Indicators API** (CC BY 4.0): population, GDP, GDP per person, growth, inflation, unemployment.
2. **IMF DataMapper API** (World Economic Outlook): fills economic figures the World Bank lacks. Check the IMF's current terms of use for your kind of site.
3. **REST Countries**: capital, currency, and a population fallback.

A source that is down or rejects a query is skipped, and the next one fills in. The job log shows what happened, for example
`World Bank: 217 countries`, `IMF DataMapper: 196 countries` or `World Bank: FAILED (...)`. Read that log first if figures are missing.
Each figure shows its data year; the panel credits the sources actually used (the World Bank licence requires this, so keep it).
The workflow refreshes the file at most weekly and keeps the last good copy between runs.

If the panel says "Economic figures aren't loaded yet", `data/stats.json` doesn't exist on your site. Open the Actions tab,
open the latest run, and read the "Fetch stats" step. Note that these figures never load in the claude.ai preview, only on the
deployed site, because the job fetches them, not your visitor's browser.

The World Bank doesn't publish **ethnicity or religion**. Those come from `data/demographics.json`, which currently covers
the original 20 countries (plus each country's currency). Add more countries there, using the same format.
Run `python3 scripts/fetch_stats.py` yourself to try it. Put your contact email in `UA` at the top of that script first.

Every country on the map is clickable. Countries without headlines yet still show stats.

## Customising
- **Add feeds:** add a line to `feeds.json` (`country` is the publisher's home country code, or `null` to rely on the text).
  This starter list has no African or South American outlets yet. Add some for better coverage there.
- **Add a country:** add it in three places: `GAZ` in `fetch_news.py`, and `C`, `CITY` and `DOT` in `index.html`.
- **Try it locally:** `python3 scripts/fetch_news.py`, then `python3 -m http.server` and open http://localhost:8000
  (the page must be served over http, not opened as a file).
