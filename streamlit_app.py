"""Streamlit view for the bundled replay and current public API results."""

import re
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from dashboard.build_data import build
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


def filter_rows(rows, query, countries, categories, sort_by):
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
    if sort_by == "Newest publication":
        return sorted(matches, key=lambda row: row["publication_date"], reverse=True)

    def deadline(row):
        return datetime.fromisoformat(
            f"{row['deadline_date']}T{row['deadline_time_local'] or '23:59:59'}{row['deadline_utc_offset']}"
        )

    return sorted(matches, key=deadline)


def chart_results(windows, countries, rows):
    stages = [
        {"Window": item["label"], "Stage": label, "Notices": item[key]}
        for item in windows
        for key, label in (("screened", "Screened"), ("open", "Open"), ("matches", "Matched"))
    ]
    counts = Counter(row["country"] for row in rows)
    names = [dict(Country="DRC" if name == COUNTRIES["Congo, Democratic Republic of"] else name,
                  Matches=counts[name]) for name in countries]
    left, right = st.columns([3, 2])
    with left:
        st.subheader("From notices to matches")
        chart = alt.Chart(pd.DataFrame(stages)).mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3).encode(
            x=alt.X("Window:N", sort=[item["label"] for item in windows], title=None),
            xOffset=alt.XOffset("Stage:N", sort=["Screened", "Open", "Matched"]),
            y=alt.Y("Notices:Q", axis=alt.Axis(tickMinStep=1)),
            color=alt.Color("Stage:N", scale=alt.Scale(domain=["Screened", "Open", "Matched"],
                                                        range=["#92b69f", "#278263", "#d88a45"])),
            tooltip=["Window", "Stage", "Notices"],
        ).properties(height=220)
        st.altair_chart(chart, width="stretch")
    with right:
        st.subheader("Matches by country")
        country_chart = alt.Chart(pd.DataFrame(names)).mark_bar(color="#3ba480", cornerRadiusEnd=3).encode(
            y=alt.Y("Country:N", sort="-x", title=None),
            x=alt.X("Matches:Q", axis=alt.Axis(tickMinStep=1)), tooltip=["Country", "Matches"],
        ).properties(height=220)
        st.altair_chart(country_chart, width="stretch")


def main():
    st.set_page_config(page_title="East Africa Tender Tracker", page_icon="📊", layout="wide")
    st.title("East Africa Tender Tracker")
    st.caption("AIMS Rwanda · BDA Project 9 · Group 7")
    mode = st.sidebar.radio("Data source", ["Historical replay", "Live World Bank API"])
    if mode == "Live World Bank API":
        days = st.sidebar.selectbox("Publication lookback", [7, 14, 30], index=1)
        if st.sidebar.button("Refresh live data"):
            live_view.clear(days)
        try:
            view = live_view(days)
        except (OSError, ValueError, KeyError) as error:
            st.warning(f"The current World Bank request failed. Showing the bundled historical replay. {error}")
            view = replay_view()
        else:
            st.caption(f"Live query from {view['start']} · Fetched {view['captured']} · Cached up to 15 minutes per lookback")
    else:
        view = replay_view()
    windows = view["windows"]
    rows = view["notices"]
    if "start" not in view:
        st.caption("Historical replay · 16 November–3 December 2026 · Deadlines evaluated at each cutoff")
        choices = {item["label"]: item["id"] for item in windows}
        selected = st.sidebar.selectbox("Publication window", ["All windows", *choices])
        if selected != "All windows":
            selected_id = choices[selected]
            windows = [item for item in windows if item["id"] == selected_id]
            rows = [row for row in rows if row["window"] == selected_id]
    st.sidebar.markdown("Change light or dark appearance in the Streamlit **Settings** menu.")
    metrics = st.columns(4)
    metrics[0].metric("Screened", sum(item["screened"] for item in windows))
    metrics[1].metric("Open at cutoff", sum(item["open"] for item in windows))
    metrics[2].metric("Keyword matches", len(rows))
    metrics[3].metric("Countries with matches", f"{len({row['country'] for row in rows})} / {len(view['countries'])}")
    chart_results(windows, view["countries"], rows)
    st.subheader("Explore tenders")
    a, b, c, d = st.columns([2, 2, 2, 1.5])
    query = a.text_input("Search by title, buyer, reference or keyword")
    countries = b.multiselect("Countries", view["countries"])
    categories = c.multiselect("Categories", sorted({row["category"] for row in rows if row["category"]}))
    sort_by = d.selectbox("Sort by", ["Earliest deadline", "Newest publication"])
    results = filter_rows(rows, query, countries, categories, sort_by)
    if not results:
        st.info("No tenders match this view.")
    else:
        columns = ["title", "country", "category", "buyer", "deadline_date", "url"]
        st.dataframe(pd.DataFrame(results)[columns], hide_index=True, width="stretch",
                     column_config={"url": st.column_config.LinkColumn("World Bank notice", display_text="Open notice")})
        st.download_button("Download filtered CSV", csv_bytes(CSV_FIELDS, ([row[field] for field in CSV_FIELDS] for row in results)),
                           file_name="group7-tender-results.csv", mime="text/csv")
    st.caption("Source: World Bank Procurement Notices API · Review the original notice before bidding.")


main()
