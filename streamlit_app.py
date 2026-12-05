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
from dashboard.email_sender import show_email_sender
from dashboard.streamlit_layout import deadline_legend, format_date, heading_html, overview_html, short_country, tender_table
from tender_tracker.digest import CSV_FIELDS, csv_bytes, select, tender_rows
from tender_tracker.notices import folded, latest_versions
from tender_tracker.runner import DEFAULT_USER_AGENT, KIGALI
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
    days = None
    with st.sidebar.container(key="tt_data_controls"):
        source = st.segmented_control("Data source", ["Local replay", "Live API"],
                                      default="Local replay", required=True, width="stretch")
        if source == "Live API":
            days = st.selectbox("Publication lookback", [7, 14, 30], index=1,
                                format_func=lambda count: f"Last {count} days")
        else:
            view = replay_view()
            choices = {item["label"]: item["id"] for item in view["windows"]}
            selected = st.selectbox("Publication window", ["All windows", *choices])

    if days is not None:
        try:
            view = live_view(days)
        except (OSError, ValueError, KeyError):
            st.warning("World Bank API unavailable. Showing local replay.")
            view = replay_view()
            selected = "All windows"
        else:
            status = f"<strong>Live API</strong> · Updated {escape(view['captured'])}"
            return view["windows"], view["countries"], view["notices"], status, days

    windows = view["windows"]
    rows = view["notices"]
    if selected != "All windows":
        window_id = choices[selected]
        windows = [item for item in windows if item["id"] == window_id]
        rows = [row for row in rows if row["window"] == window_id]
    period = "16 Nov–3 Dec" if selected == "All windows" else selected
    status = f"<strong>Local replay</strong> · {escape(period)} 2026"
    return windows, view["countries"], rows, status, days


FILTER_KEYS = ("tt_query", "tt_countries", "tt_categories")


def clear_filters():
    for key in FILTER_KEYS:
        st.session_state.pop(key, None)


def tender_filters(rows, countries):
    with st.container(key="tt_filters", horizontal=True, vertical_alignment="bottom"):
        query = st.text_input("Search", placeholder="Title, buyer or reference", key=FILTER_KEYS[0], width=360)
        locations = st.multiselect("Countries", countries, format_func=short_country, key=FILTER_KEYS[1], width=205)
        categories = st.multiselect("Categories", sorted({row["category"] for row in rows if row["category"]}),
                                    key=FILTER_KEYS[2], width=220)
        if query or locations or categories:
            st.button("Clear filters", on_click=clear_filters)
    return query, locations, categories


def explore_tenders(rows, countries, windows):
    st.subheader("Tenders", anchor=False)
    filters = tender_filters(rows, countries)
    as_of = evaluation_time(windows, datetime.now(KIGALI))
    results = order_by_deadline(filter_rows(rows, *filters), as_of)
    if not results:
        st.info("No tenders match your filters." if rows else "No matches in this window.")
        return
    with st.container(key="tt_result_tools", horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
        count = str(len(rows)) if len(results) == len(rows) else f"{len(results)} of {len(rows)}"
        unit = "tender" if len(rows) == 1 else "tenders"
        st.html(f'<p class="tt-result-meta"><strong>{count} {unit}</strong> · As of {format_date(as_of.date())}</p>')
        exported_at = as_of.isoformat(timespec="seconds")
        export_rows = (
            [row[field] for field in CSV_FIELDS] + [deadline.label, exported_at]
            for row, deadline in results
        )
        st.download_button("Download CSV",
                           csv_bytes((*CSV_FIELDS, "deadline_status", "deadline_status_as_of"), export_rows),
                           file_name="group7-tender-results.csv", mime="text/csv", type="primary")
    page_size = 12
    if len(results) > page_size:
        page = st.selectbox("Results page", range(1, (len(results) - 1) // page_size + 2), width=155)
        results = results[(page - 1) * page_size:page * page_size]
    st.html(tender_table(results))


def main():
    st.set_page_config(page_title="East Africa Tender Tracker", page_icon="📊", layout="wide",
                       initial_sidebar_state="auto")
    st.html(ROOT / "dashboard" / "streamlit.css")
    heading = st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="bottom")
    windows, countries, rows, status, live_days = data_controls()
    with st.sidebar.expander("Deadline labels"):
        st.html(deadline_legend())
    with st.sidebar.expander("Email sender"):
        show_email_sender(ROOT, live_days=live_days)
    with heading:
        st.html(heading_html(status))
        if live_days is not None:
            st.button("Refresh live data", on_click=live_view.clear, args=(live_days,))
    metrics, charts = overview_html(windows, countries, rows)
    st.html(metrics)
    explore_tenders(rows, countries, windows)
    st.html(charts)
    st.caption("[World Bank Procurement Notices](https://datacatalog.worldbank.org/search/dataset/0037795/world-bank-procurement-notices)")


main()
