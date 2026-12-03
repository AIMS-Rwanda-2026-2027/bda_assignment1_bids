# Group 7 · BDA Project 9 · Tender Tracker

The tracker finds open World Bank tenders mentioning data, statistics, surveys, evaluation, ICT, and related work in Rwanda, Kenya, Uganda, Tanzania, Burundi, and the Democratic Republic of the Congo. It collects the notice fields, saves a CSV sorted by deadline, and prepares an email with the new and updated notice counts for each country. Group 7 adapted the [World Bank project template](https://github.com/worldbank/template) for the repository layout.

## Interactive dashboard

Open `dashboard/index.html` in a browser to explore the three verified replay windows. Click the screening chart to change the publication window. Click a country to filter the opportunities table, or use the search and category controls. Each tender opens a detail view with its public source link. **Download CSV** exports the current results.

The dashboard uses the included 16 November–3 December 2026 snapshot, so it works offline during the presentation. The Python tracker below queries the live API. Regenerate the dashboard's bundled data for these same replay windows with `python3 dashboard/build_data.py`.

## Run it

Use Python 3.10 or later and an internet connection. The tracker uses the Python standard library. From the project root, run:

```sh
python3 run_tracker.py
```

The default run writes three files in `outputs/`: a tender CSV, a country-count CSV, and an `.eml` email preview. Open the `.eml` in a mail client to inspect the body and attachment. The first run scans seven calendar dates, including today. Use `--output-dir PATH` to choose another directory.

To reproduce one of the submitted samples, run:

```sh
python3 run_tracker.py --since 2026-11-23 --as-of 2026-11-29
```

A dated replay scans the inclusive publication window and evaluates deadlines at the end of the given Kigali date. Replays use the API's current records, which can reflect later edits to old notices. Live previews read existing tracking state and leave the delivery history intact. `--track` records a run locally for testing without SMTP. Use a separate `--state-file` when testing `--track` alongside a real deployment.

An optional package install gives you the `tender-tracker` command:

```sh
python3 -m pip install .
tender-tracker --help
```

## Email and schedule

Copy `.env.example` to `.env`. Fill in `SMTP_USER`, `SMTP_PASSWORD`, and `TEAM_EMAILS` with your SMTP login and the team's comma-separated addresses. Set `SMTP_FROM` only if your provider uses a separate sender address. For Gmail, use an app password. Port 465 uses implicit TLS and port 587 uses STARTTLS. Set `TRACKER_USER_AGENT` to identify the group and include a coursework contact if available. The project ignores `.env`, SQLite state, and live digest previews in Git.

```sh
python3 run_tracker.py --send
```

We chose cron on an always-on Linux host because it can reuse the same local SQLite database and secret settings on each run. [The cron example](docs/cron.example) runs Monday and Thursday at 08:00 Kigali time on a UTC host. Replace its project and Python paths before installing it with `crontab -e`. Keep one scheduled sender for the group so all runs share the delivery history. The schedule and live mailbox require the group's host and SMTP settings.

## How it works

1. The [World Bank Procurement Notices API](https://search.worldbank.org/api/v2/procnotices) supplies the six-country feed in descending publication-date order. The client requests only needed fields, waits between requests, and stops paging at the cutoff. We chose this official endpoint when the linked [Finances One API](https://financesone.worldbank.org/api-explorer?id=DS00979) returned HTTP 403. The notice API also exposes buyer and bid-reference fields. Its `robots.txt` returned HTTP 404, and the tracker uses the public API without scraping pages. [World Bank terms](https://www.worldbank.org/ext/en/legal/terms-conditions)
2. We group notices by country, project ID, and borrower bid reference when available. Otherwise, the notice ID is the key. Publication date and then the numeric World Bank notice ID identify the latest version. We choose the version before applying filters so a newer award can supersede its earlier call. Project name, ID, and buyer are blank when the API omits them.
3. The title is screened with whole-word English and French keywords. Matching ignores case and accents, so `data` matches `data collection` and `évaluation` matches `evaluation`. Open notices need a published opportunity type and a future submission deadline. The script interprets deadline times as local to the country, uses Kinshasa time for DRC, and treats date-only deadlines as open through the end of that local day. Verify the actual deadline and scope on the full notice.
4. Each successful scheduled run stores a fingerprint of the delivered rows. The next run overlaps the last successful date by six calendar days to catch late listings. Previously delivered tenders are also checked against the API's active listings for older amendments. Unchanged rows are suppressed and updated rows are counted separately. A failed SMTP attempt leaves the last completed run intact. If a server accepts a digest for some recipients and then reports an error, a retry can send it again to recipients who received it.

## Files and review

- `src/tender_tracker/` contains the API client, notice screening, digest generation, and CLI.
- `outputs/` contains three replay windows. Each has a tender CSV, six-country totals, and an email preview generated by the tracker. Dates reflect the replay, and some deadlines have since passed.
- `docs/visual_review.md` records the manual title check and explains the sample counts.
- `docs/Group7_Tender_Tracker.pptx` is the presentation.
- `tests/` checks the keyword, deadline, notice-version, pagination, and digest retry behavior. Run `PYTHONPATH=src python3 -m unittest discover -s tests -v` on a POSIX shell, or install the package first and run `python -m unittest discover -s tests -v`.

Data source is the [World Bank Group Procurement Notices dataset](https://datacatalog.worldbank.org/search/dataset/0037795/world-bank-procurement-notices), licensed CC BY 4.0. Group 7 filtered and normalized the sample outputs.
