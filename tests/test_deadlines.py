from datetime import datetime, timedelta, timezone
from unittest import TestCase

from dashboard.deadlines import classify_deadline, deadline_at, evaluation_time, order_by_deadline

KIGALI = timezone(timedelta(hours=2))
NOW = datetime(2026, 12, 4, 12, tzinfo=KIGALI)


def tender(notice_id, day, clock="12:00", offset="+0200"):
    return {
        "notice_id": notice_id,
        "deadline_date": day,
        "deadline_time_local": clock,
        "deadline_utc_offset": offset,
        "country": "Rwanda",
    }


class DeadlineStatusTests(TestCase):
    def test_thresholds_and_expiry(self):
        cases = (
            ("2026-12-04", "12:00", "passed"),
            ("2026-12-04", "12:01", "urgent"),
            ("2026-12-07", "12:00", "urgent"),
            ("2026-12-07", "12:01", "soon"),
            ("2026-12-11", "12:00", "soon"),
            ("2026-12-11", "12:01", "upcoming"),
        )
        for day, clock, expected in cases:
            with self.subTest(day=day, clock=clock):
                self.assertEqual(classify_deadline(tender("OP1", day, clock), NOW).status, expected)
        self.assertEqual(classify_deadline(tender("OP1", "2026-12-04", "12:01"), NOW).countdown, "Under 1 hour left")
        self.assertEqual(classify_deadline(tender("OP1", "2026-12-07", "15:30"), NOW).countdown, "3 days 3h left")

    def test_local_deadlines_sort_by_instant_with_expired_and_unknown_last(self):
        rows = [
            tender("unknown", ""), tender("later", "2026-12-04", "15:00", "+0200"),
            tender("passed", "2026-12-04", "11:00"), tender("sooner", "2026-12-04", "15:30", "+0300"),
            tender("invalid", "2026-12-05", "nonsense"),
        ]
        ordered = order_by_deadline(rows, NOW)
        self.assertEqual([row["notice_id"] for row, _ in ordered], ["sooner", "later", "passed", "invalid", "unknown"])

    def test_date_only_uses_local_end_of_day(self):
        row = tender("OP1", "2026-12-04", "", "")
        self.assertEqual(deadline_at(row), NOW.replace(hour=23, minute=59, second=59, microsecond=999999))
        self.assertEqual(classify_deadline(row, NOW).status, "urgent")

    def test_replay_uses_latest_selected_cutoff_and_live_uses_now(self):
        windows = [{"end": "2026-11-29"}, {"end": "2026-12-03"}]
        cutoff = evaluation_time(windows, NOW)
        self.assertEqual(cutoff, NOW.replace(day=3, hour=23, minute=59, second=59, microsecond=999999))
        self.assertEqual(evaluation_time([{"id": "live"}], NOW), NOW)
