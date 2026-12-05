# Group 7 · BDA Project 9 · Tender Tracker

The tracker finds open World Bank tenders mentioning data, statistics, surveys, evaluation, ICT, and related work in Rwanda, Kenya, Uganda, Tanzania, Burundi, and the Democratic Republic of the Congo. It collects the notice fields, saves a CSV sorted by deadline, and prepares an email with the new and updated notice counts for each country. Group 7 adapted the [World Bank project template](https://github.com/worldbank/template) for the repository layout.

## Interactive dashboard

Open `dashboard/index.html` in a browser, or sign in to the [hosted Sites dashboard](https://aims-group7-tender-tracker.resilientmyna16.chatgpt.site). Click a chart to change the publication window or country, use the table filters, and open tender details from the title. **Download CSV** exports the current results. The header theme button switches between light and dark and saves the preference in your browser.

Sites and the offline copy use the same 16 November–3 December 2026 snapshot. Running the tracker refreshes the local digest output. The separate Streamlit app can query the live API on demand. Regenerate the dashboard's bundled data for these same replay windows with `python3 dashboard/build_data.py`.

```sh
python3 -m pip install -r requirements.txt
python3 -m streamlit run streamlit_app.py
```

In the Streamlit dashboard, use the sidebar to choose **Local replay** or **Live API** and set the publication window or lookback. Search and the country and category filters sit above the table. Live requests use a 15-minute cache. The results table lists open tenders soonest first and shows an urgency badge in the deadline column. Red means within 3 days, amber means over 3 and up to 7 days, and green means over 7 days. Deadlines that have passed and unavailable dates appear last. The live view uses the current time and the replay uses the end of the latest selected window. Expand **Deadline labels** in the sidebar for the thresholds and **Details** in a row for the notice information. **Download CSV** includes the badge text and its reference timestamp. Choose light or dark under **Settings** in Streamlit’s menu. Its Community Cloud entry point is `streamlit_app.py` on `main`. [Open the Streamlit dashboard](https://group-7-bda-bids.streamlit.app/)

## Run it

Use Python 3.10 or later and an internet connection. The command-line tracker uses the Python standard library. From the project root, run the preview:

```sh
python3 run_tracker.py
```

The default run writes three files in `outputs/`. Use `--output-dir PATH` to choose another directory.

- `tenders_<tag>.csv` has one row per open match included in the digest, sorted by deadline. It includes the notice fields, source link, matched keywords, and digest status.
- `countries_<tag>.csv` has new and updated counts for each of the six countries, including zeros.
- `digest_<tag>.eml` is the saved email and contains the same country counts and the tender CSV attachment. Open it in a mail client to inspect it.

A zero-match run saves the same three files with a header-only tender CSV. A live run uses a Kigali timestamp in the filenames. A replay uses the publication dates. The first live run scans seven calendar dates, including today.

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
python3 run_tracker.py --test-email
python3 run_tracker.py --check-email-config
python3 run_tracker.py --send
```

`--test-email` sends a header-only CSV to the `SMTP_USER` mailbox and leaves the production delivery state alone. `--check-email-config` checks required settings locally. `--send` uses the effective recipient list, saves the outputs, and emails open matches in the publication window, including unchanged notices, plus qualifying updates to previously sent notices. A successful zero-match run still records the completed check. The SMTP implementation lives in `src/tender_tracker/digest.py`, and `run_tracker.py` is the entry point.

We chose cron on an always-on Linux host to reuse the local SQLite database and SMTP settings. The job runs Monday and Thursday at 08:00 Kigali time. In [the cron example](docs/cron.example), choose `0 8` for a Kigali host, `0 9` for a Nairobi/EAT host, or `0 6` for a UTC host. These are the same instant. Cronie also supports `CRON_TZ=Africa/Kigali`. Replace both paths and add just one job with `crontab -e`. Verify with `crontab -l` and check `tracker.log` after the first scheduled run.

To send a digest on demand, run `python3 run_tracker.py --send` from the project folder on that host. It shares the scheduled job’s delivery history when both use the same `.state/tracker.sqlite3`. The **Refresh live data** button updates the dashboard view.

### Streamlit email sender

Set `EMAIL_ADMIN_PASSWORD` to a strong, unique passcode in your local `.env`. Open **Email sender** in the sidebar and unlock it. Use **Add recipient**, or select an address and click **Remove recipient**. Both actions apply to the effective list, including addresses initially supplied by `TEAM_EMAILS`. `SMTP_FROM` sets the sender when configured and `SMTP_USER` is the default. **Send live digest** uses the same runner as the CLI and reports when zero new or updated open matches were found. In Live API mode, a manual send uses the selected publication lookback. In Local replay mode, it uses the scheduled live collection window. Table filters affect browsing and CSV downloads. Recipient changes are saved in `.state/tracker.sqlite3`, so local cron picks them up when it uses that same file.

For the hosted dashboard, open **Manage app → Settings → Secrets** and add an `[email]` section. Copy your SMTP settings, initial recipients, and admin passcode into it using TOML:

```toml
[email]
EMAIL_ADMIN_PASSWORD = "your-admin-passcode"
SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465
SMTP_USER = "sender@example.com"
SMTP_PASSWORD = "your-smtp-app-password"
TEAM_EMAILS = "first@example.com,second@example.com"
```

Keep the permanent hosted recipient list in `TEAM_EMAILS`. Remove an address there too if it should stay removed after a Cloud reset. Community Cloud can reset the local SQLite file that stores dashboard recipient changes and delivery history. [Streamlit secrets](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management) · [Local storage](https://docs.streamlit.io/develop/concepts/connections/connecting-to-data)

## How it works

1. The [World Bank Procurement Notices API](https://search.worldbank.org/api/v2/procnotices) supplies the six-country feed in descending publication-date order. The client requests only needed fields, waits between requests, and stops paging at the cutoff. The linked [Finances One API](https://financesone.worldbank.org/api-explorer?id=DS00979) returned HTTP 403 on 3 December 2026. Both APIs returned HTTP 200 with JSON on 4 December. The notice API exposes buyer, project name, and bid reference, so it remains the source. A structured feed avoids scraping HTML and supports smaller, paginated requests. [World Bank terms](https://www.worldbank.org/ext/en/legal/terms-conditions)
2. We group notices by country, project ID, and borrower bid reference when available. Otherwise, the notice ID is the key. Publication date and then the numeric World Bank notice ID identify the latest version. We choose the version before applying filters so a newer award can supersede its earlier call. Project name, ID, and buyer are blank when the API omits them.
3. The title is screened with whole-word English and French keywords. Matching ignores case and accents, so `data` matches `data collection` and `évaluation` matches `evaluation`. Open notices need a published opportunity type and a future submission deadline. The script interprets deadline times as local to the country, uses Kinshasa time for DRC, and treats date-only deadlines as open through the end of that local day. Verify the actual deadline and scope on the full notice.
4. Each successful scheduled run stores a fingerprint of the delivered rows. The next run overlaps the last successful date by six calendar days to catch late listings. Previously delivered tenders are also checked against the API's active listings for older amendments. Unchanged open rows in the window are included and labeled unchanged. Updated rows are counted separately. A failed SMTP attempt leaves the last completed run intact. If a server accepts a digest for some recipients and then reports an error, a retry can send it again to recipients who received it.

## Files and review
 
- `src/tender_tracker/` contains the API client, notice screening, digest generation, and CLI.
- `outputs/` contains three replay windows. Each has a tender CSV, six-country totals, and an email preview generated by the tracker. Dates reflect the replay, and some deadlines have since passed.
- `docs/visual_review.md` records the manual title check and explains the sample counts.
- `docs/Group7_Tender_Tracker.pptx` is the presentation.
- `docs/Group7_Technical_Guide.pdf` is the setup, code walkthrough, and presentation guide.
- `tests/` checks the keyword, deadline, notice-version, pagination, and digest retry behavior. Run `PYTHONPATH=src python3 -m unittest discover -s tests -v` on a POSIX shell, or install the package first and run `python -m unittest discover -s tests -v`.

Data source is the [World Bank Group Procurement Notices dataset](https://datacatalog.worldbank.org/search/dataset/0037795/world-bank-procurement-notices), licensed CC BY 4.0. Group 7 filtered and normalized the sample outputs.
