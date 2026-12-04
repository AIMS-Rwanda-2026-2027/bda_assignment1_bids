"""Streamlit view for the bundled replay and current public API results."""

import re
import sys
from datetime import datetime, timedelta
from html import escape
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from dashboard.build_data import build
from dashboard.deadlines import evaluation_time, order_by_deadline
from dashboard.streamlit_layout import deadline_legend, format_date, hero_html, overview_html, short_country, tender_table
from tender_tracker.__main__ import DEFAULT_USER_AGENT, KIGALI
from tender_tracker.digest import CSV_FIELDS, csv_bytes, select, tender_rows
from tender_tracker.notices import folded, latest_versions
from tender_tracker.world_bank import COUNTRIES, WorldBank


@st.cache_data
def replay_view():
    return build(ROOT / "outputs")


@st.cache_data(ttl=900, max_entries=3, show_spinner="Querying the World Bank Procurement Notices API…")
def live_view(days):
    now = datetime.now(KIGALI)
    start = now.date() - timedelta(days=days - 1)
    raw = WorldBank(DEFAULT_USER_AGENT).notices(since=start)
    versions = latest_versions(raw, now.date())
    matched, screened, opened = select(versions, start, now, {}, {})
    rows = [dict(zip(CSV_FIELDS, row)) for row in tender_rows(matched)]
    return {
        "captured": now.strftime("%d %b %Y, %H:%M Kigali"),
        "start": start.isoformat(),
        "windows": [dict(id="live", label=f"Last {days} days", screened=screened,
                         open=opened, matches=len(rows))],
        "notices": rows,
        "countries": list(COUNTRIES.values()),
    }


def filter_rows(rows, query, countries, categories):
    words = re.findall(r"\S+", folded(query))
    matches = []
    for row in rows:
        if countries and row["country"] not in countries:
            continue
        if categories and row["category"] not in categories:
            continue
        searchable = " ".join(str(row.get(key) or "") for key in (
            "title", "buyer", "notice_id", "bid_reference", "matched_keywords", "project_name",
        ))
        if all(word in folded(searchable) for word in words):
            matches.append(row)
    return matches


def data_controls():
    """Load the chosen feed and limit the view to its selected publication window."""
    with st.container(key="tt_data_controls", horizontal=True, vertical_alignment="bottom", gap="medium"):
        source = st.segmented_control("Data source", ["Historical replay", "Live API"],
                                      default="Historical replay", required=True)
        if source == "Live API":
            days = st.selectbox("Publication lookback", [7, 14, 30], index=1,
                                format_func=lambda count: f"Last {count} days", width=220)
            refresh = st.button("Refresh live data")
        else:
            view = replay_view()
            choices = {item["label"]: item["id"] for item in view["windows"]}
            selected = st.selectbox("Publication window", ["All windows", *choices], width=250)

    if source == "Live API":
        if refresh:
            live_view.clear(days)
        try:
            view = live_view(days)
        except (OSError, ValueError, KeyError):
            st.warning("The World Bank API is unavailable. Showing the bundled historical replay.")
            view = replay_view()
            selected = "All windows"
        else:
            status = f"<strong>Live API</strong> · Since {format_date(view['start'])} · Fetched {escape(view['captured'])}"
            return view["windows"], view["countries"], view["notices"], status

    windows = view["windows"]
    rows = view["notices"]
    if selected != "All windows":
        window_id = choices[selected]
        windows = [item for item in windows if item["id"] == window_id]
        rows = [row for row in rows if row["window"] == window_id]
    status = "<strong>Historical replay</strong> · 16 Nov–3 Dec 2026 · Deadlines evaluated at each cutoff"
    return windows, view["countries"], rows, status


def explore_tenders(rows, countries, windows):
    st.subheader("Explore tenders", anchor=False)
    with st.container(key="tt_filters"):
        query = st.text_input("Search tenders", placeholder="Title, buyer, bid reference or keyword")
        with st.container(horizontal=True, gap="medium"):
            locations = st.multiselect("Countries", countries, format_func=short_country, width=275)
            categories = st.multiselect("Categories", sorted({row["category"] for row in rows if row["category"]}),
                                        width=275)
    as_of = evaluation_time(windows, datetime.now(KIGALI))
    results = order_by_deadline(filter_rows(rows, query, locations, categories), as_of)
    if not results:
        message = "Try a different search term, country or category." if rows else "This window has no open notices matching the title keywords."
        st.info(f"No tenders match this view. {message}")
        return
    with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
        st.markdown(f"**{len(results)} of {len(rows)} {'tender' if len(rows) == 1 else 'tenders'}**")
        exported_at = as_of.isoformat(timespec="seconds")
        export_rows = (
            [row[field] for field in CSV_FIELDS] + [deadline.label, exported_at]
            for row, deadline in results
        )
        st.download_button("Download filtered CSV",
                           csv_bytes((*CSV_FIELDS, "deadline_status", "deadline_status_as_of"), export_rows),
                           file_name="group7-tender-results.csv", mime="text/csv", type="primary")
    st.html(deadline_legend(as_of, "end" in windows[0]))
    page_size = 12
    if len(results) > page_size:
        page = st.selectbox("Results page", range(1, (len(results) - 1) // page_size + 2), width=155)
        results = results[(page - 1) * page_size:page * page_size]
    st.html(tender_table(results))


def main():
    st.set_page_config(page_title="East Africa Tender Tracker", page_icon="📊", layout="wide")
    st.html(ROOT / "dashboard" / "streamlit.css")
    st.html(hero_html())
    windows, countries, rows, status = data_controls()
    st.html(f'<p class="tt-source">{status}</p>')
    metrics, charts = overview_html(windows, countries, rows)
    st.html(metrics)
    explore_tenders(rows, countries, windows)
    st.subheader("Screening and country breakdown", anchor=False)
    st.html(charts)
    st.caption("Source: World Bank Procurement Notices API · Review the original notice before bidding.")


main()
