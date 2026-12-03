"""Normalize notices, choose the latest version, and screen for open data work."""

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from urllib.parse import quote

from .world_bank import COUNTRIES, NOTICE_URL, publication_date

CATEGORY = {
    "CS": "Consulting services", "CW": "Works", "GO": "Goods",
    "NC": "Non-consulting services",
}
UTC_OFFSETS = {
    "Rwanda": 2, "Kenya": 3, "Uganda": 3, "Tanzania": 3, "Burundi": 2,
    "Democratic Republic of the Congo": 1,
}
OPEN_TYPES = {
    "invitation for bids", "invitation to bid", "invitation for prequalification",
    "request for expression of interest", "request for expressions of interest",
    "request for bids", "request for proposals", "request for quotations", "request for quotation",
    "invitation for initial selection", "request for initial selection", "specific procurement notice",
}
KEYWORDS = (
    "data", "statistics", "statistical", "survey", "surveys", "census", "evaluation",
    "evaluations", "monitoring", "ICT", "digital", "digitization", "digitalization",
    "database", "databases", "information system", "information systems", "dashboard",
    "données", "statistique", "statistiques", "enquête", "enquêtes", "recensement",
    "suivi-évaluation", "numérique", "numérisation",
    "digitalisation", "informatique", "TIC", "système d'information",
)


def text(value) -> str:
    return " ".join(str(value or "").split())


def folded(value: str) -> str:
    value = value.casefold().replace("’", "'").replace("–", "-").replace("‑", "-")
    return "".join(char for char in unicodedata.normalize("NFD", value) if not unicodedata.combining(char))


PATTERNS = [(word, re.compile(r"(?<!\w)" + re.escape(folded(word)) + r"(?!\w)")) for word in KEYWORDS]


def keyword_matches(title: str) -> tuple[str, ...]:
    normalized = folded(title)
    return tuple(word for word, pattern in PATTERNS if pattern.search(normalized))


@dataclass(frozen=True)
class Notice:
    notice_id: str
    title: str
    notice_type: str
    status: str
    country: str
    project_id: str
    project_name: str
    buyer: str
    category: str
    published: date
    deadline: date | None
    deadline_time: str
    url: str
    bid_reference: str

    @classmethod
    def from_api(cls, row: dict):
        notice_id = text(row.get("id"))
        published = publication_date(row)
        if not notice_id or published is None:
            return None
        country = COUNTRIES[row["project_ctry_name"]]
        category = text(row.get("procurement_group"))
        deadline = text(row.get("submission_deadline_date"))
        return cls(
            notice_id, text(row.get("bid_description")), text(row.get("notice_type")),
            text(row.get("notice_status")), country, text(row.get("project_id")),
            text(row.get("project_name")), text(row.get("contact_organization")),
            CATEGORY.get(category, category), published, date.fromisoformat(deadline[:10]) if deadline else None,
            text(row.get("submission_deadline_time")), NOTICE_URL + quote(notice_id, safe=""),
            text(row.get("bid_reference_no")),
        )

    @property
    def key(self) -> str:
        if self.project_id and self.bid_reference:
            return f"{self.country}:{self.project_id.upper()}:{self.bid_reference.casefold()}"
        return self.notice_id

    @property
    def version_order(self) -> tuple:
        # OP notice numbers increase within a publication day. A deadline can be shortened.
        suffix = self.notice_id.removeprefix("OP")
        number = int(suffix) if suffix.isdecimal() else -1
        return self.published, number, self.notice_id

    def deadline_at(self) -> datetime | None:
        if self.deadline is None:
            return None
        local_zone = timezone(timedelta(hours=UTC_OFFSETS[self.country]))
        try:
            local_time = time.fromisoformat(self.deadline_time) if self.deadline_time else time.max
        except ValueError:
            return None
        return datetime.combine(self.deadline, local_time, local_zone)

    def is_open(self, now: datetime) -> bool:
        deadline = self.deadline_at()
        return (
            self.status.casefold() == "published"
            and self.notice_type.casefold() in OPEN_TYPES
            and deadline is not None
            and now < deadline
        )


def latest_versions(rows, as_of: date) -> dict[str, Notice]:
    by_id = {}
    for row in rows:
        notice = Notice.from_api(row)
        if notice is not None and notice.published <= as_of:
            old = by_id.get(notice.notice_id)
            if old is None or old.version_order < notice.version_order:
                by_id[notice.notice_id] = notice
    by_tender = {}
    for notice in by_id.values():
        old = by_tender.get(notice.key)
        if old is None or old.version_order < notice.version_order:
            by_tender[notice.key] = notice
    return by_tender
