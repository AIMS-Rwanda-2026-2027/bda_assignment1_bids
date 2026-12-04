"""Presentation helpers for the Streamlit dashboard. All feed text is escaped."""

from collections import Counter
from datetime import date
from html import escape
from math import ceil
from urllib.parse import urlsplit

DRC = "Democratic Republic of the Congo"
STAGES = (("screened", "Screened"), ("open", "Open"), ("matches", "Matched"))


def short_country(name):
    return "DRC" if name == DRC else name


def format_date(value):
    if not value:
        return "Not supplied"
    day = date.fromisoformat(str(value))
    return f"{day.day} {day:%b %Y}"


def hero_html():
    return """
    <header class="tt-hero">
      <div class="tt-brand"><span class="tt-mark" aria-hidden="true"><i></i><i></i><i></i></span>
        AIMS Rwanda · BDA Group 7</div>
      <h1>East Africa<br class="tt-small-break"> Tender Tracker</h1>
      <p>Find public procurement opportunities for data, surveys, evaluation and ICT across six countries.</p>
    </header>
    """


def overview_html(windows, countries, rows):
    screened = sum(item["screened"] for item in windows)
    opened = sum(item["open"] for item in windows)
    matches = Counter(item["country"] for item in rows)
    metrics = (
        ("Screened", str(screened), "Latest versions reviewed"),
        ("Open at cutoff", str(opened), "Published calls with time to bid"),
        ("Keyword matches", str(len(rows)), "Relevant terms in the title"),
        ("Countries with matches", f"{len(matches)} / {len(countries)}", "Across the selected window"),
    )
    metric_cards = "".join(
        f'<article class="tt-metric{" tt-metric-focus" if name == "Keyword matches" else ""}">'
        f'<p>{name}</p><strong>{value}</strong><small>{description}</small></article>'
        for name, value, description in metrics
    )
    return (
        f'<div class="tt-metrics" aria-label="Selected window totals">{metric_cards}</div>'
        f'<div class="tt-charts">{screening_chart(windows)}{country_chart(countries, matches)}</div>'
    )


def screening_chart(windows):
    largest = max((window["screened"] for window in windows), default=0)
    step = max(1, ceil(largest / 40) * 10)
    ceiling = 4 * step
    legend = "".join(f'<span><i class="tt-{key}"></i>{label}</span>' for key, label in STAGES)
    ticks = "".join(f'<span style="--position:{level * 25}%">{level * step}</span>' for level in range(5))
    grid = "".join(f'<i style="--position:{level * 25}%"></i>' for level in range(5))
    groups = []
    for window in windows:
        label = escape(window["label"])
        summary = ", ".join(f"{window[key]} {stage.lower()}" for key, stage in STAGES)
        bars = "".join(
            f'<div class="tt-bar tt-{key}" style="--value:{100 * window[key] / ceiling:.2f}%"'
            f' title="{stage} · {window[key]}"><span>{window[key]}</span></div>'
            for key, stage in STAGES
        )
        groups.append(f'<div class="tt-window" role="group" aria-label="{label}, {summary}">'
                      f'<div class="tt-bars" aria-hidden="true">{bars}</div>'
                      f'<div class="tt-window-label" aria-hidden="true">{label}</div></div>')
    return f'''
    <section class="tt-panel" aria-labelledby="tt-screening-heading">
      <div class="tt-panel-heading"><h2 id="tt-screening-heading">From notices to matches</h2>
        <p>How many notices remained after each screening step.</p></div>
      <div class="tt-legend" aria-hidden="true">{legend}</div>
      <div class="tt-plot"><div class="tt-ticks" aria-hidden="true">{ticks}</div>
        <div class="tt-plot-right"><div class="tt-gridlines" aria-hidden="true">{grid}</div>
          <div class="tt-window-groups" style="--windows:{len(windows)}">{''.join(groups)}</div>
        </div>
      </div>
    </section>
    '''


def country_chart(countries, matches):
    maximum = max(1, max(matches.values(), default=0))
    rankings = sorted(countries, key=lambda name: (-matches[name], short_country(name)))
    lines = "".join(
        f'<li aria-label="{escape(name)}, {matches[name]} {"match" if matches[name] == 1 else "matches"}">'
        f'<span class="tt-country-name" title="{escape(name)}">{escape(short_country(name))}</span>'
        f'<span class="tt-track" aria-hidden="true"><i style="--value:{100 * matches[name] / maximum:.2f}%"></i></span>'
        f'<strong aria-hidden="true">{matches[name]}</strong></li>'
        for name in rankings
    )
    return f'''
    <section class="tt-panel" aria-labelledby="tt-country-heading">
      <div class="tt-panel-heading"><h2 id="tt-country-heading">Matches by country</h2>
        <p>Keyword matches in the selected publication window.</p></div>
      <ul class="tt-ranking">{lines}</ul>
    </section>
    '''


def tender_cards(rows):
    cards = []
    for row in rows:
        time = str(row["deadline_time_local"] or "")
        offset = str(row["deadline_utc_offset"] or "")
        deadline_time = f"{time} · UTC{offset[:3]}:{offset[3:]}" if time and offset else time
        details = (
            ("Notice ID", row["notice_id"]),
            ("Published", format_date(row["publication_date"])),
            ("Project", " · ".join(filter(None, (row["project_name"], row["project_id"])))),
            ("Bid reference", row["bid_reference"]),
            ("Notice type", row["notice_type"]),
            ("Matched keywords", row["matched_keywords"]),
        )
        fields = "".join(f'<div><dt>{name}</dt><dd>{escape(str(value or "Not supplied"))}</dd></div>' for name, value in details)
        url = urlsplit(str(row["url"]))
        link = (f'<a href="{escape(url.geturl())}" target="_blank" rel="noopener noreferrer">World Bank notice</a>'
                if url.scheme == "https" and url.netloc == "projects.worldbank.org" else "")
        cards.append(f'''
        <article class="tt-tender">
          <div class="tt-tags"><span>{escape(short_country(row["country"]))}</span>
            <span>{escape(row["category"] or "Category unavailable")}</span></div>
          <h3>{escape(row["title"])}</h3>
          <p class="tt-buyer">{escape(row["buyer"] or "Buyer not supplied")}</p>
          <div class="tt-tender-meta"><span>Deadline <strong>{format_date(row["deadline_date"])}</strong>
            {f'<small>{escape(deadline_time)}</small>' if deadline_time else ''}</span>{link}</div>
          <details><summary>Tender details</summary><dl>{fields}</dl></details>
        </article>
        ''')
    return f'<div class="tt-results">{"".join(cards)}</div>'
