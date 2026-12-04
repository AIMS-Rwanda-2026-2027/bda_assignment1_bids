"""Derive urgency from the original tender deadline and a reporting cutoff."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

from tender_tracker.notices import UTC_OFFSETS

URGENT_DAYS = 3
SOON_DAYS = 7
STATUS_LABELS = {
    "urgent": "Urgent",
    "soon": "Due soon",
    "upcoming": "Upcoming",
    "passed": "Passed",
    "unknown": "Date unavailable",
}


@dataclass(frozen=True)
class Deadline:
    at: datetime | None
    status: str
    countdown: str = ""

    @property
    def label(self):
        return STATUS_LABELS[self.status]

    @property
    def sort_key(self):
        return self.at is None, self.status == "passed", self.at


def evaluation_time(windows, now: datetime) -> datetime:
    """Compare a replay selection at the end of its latest window in Kigali."""
    end = max((date.fromisoformat(window["end"]) for window in windows if "end" in window), default=None)
    return datetime.combine(end, time.max, now.tzinfo) if end else now


def deadline_at(row) -> datetime | None:
    try:
        day = date.fromisoformat(str(row.get("deadline_date") or ""))
        clock = time.fromisoformat(str(row["deadline_time_local"])) if row.get("deadline_time_local") else time.max
        offset = row.get("deadline_utc_offset")
        if offset:
            zone = time.fromisoformat(f"00:00{offset}").tzinfo
        else:
            zone = timezone(timedelta(hours=UTC_OFFSETS[row["country"]]))
        return datetime.combine(day, clock, zone) if zone else None
    except (ValueError, KeyError):
        return None


def classify_deadline(row, as_of: datetime) -> Deadline:
    at = deadline_at(row)
    if at is None:
        return Deadline(None, "unknown")
    remaining = at - as_of
    if remaining <= timedelta(0):
        return Deadline(at, "passed")
    days, hours = divmod(int(remaining.total_seconds() // 3600), 24)
    if days:
        duration = f"{days} {'day' if days == 1 else 'days'}"
        countdown = f"{duration} {hours}h left" if hours else f"{duration} left"
    elif not hours:
        countdown = "Under 1 hour left"
    else:
        countdown = f"{hours} {'hour' if hours == 1 else 'hours'} left"
    if remaining <= timedelta(days=URGENT_DAYS):
        return Deadline(at, "urgent", countdown)
    if remaining <= timedelta(days=SOON_DAYS):
        return Deadline(at, "soon", countdown)
    return Deadline(at, "upcoming", countdown)


def order_by_deadline(rows, as_of: datetime):
    ranked = [(row, classify_deadline(row, as_of)) for row in rows]
    return sorted(ranked, key=lambda result: (result[1].sort_key, str(result[0]["notice_id"])))
