import csv
import io
import os
import smtplib
import sqlite3
import unittest
from contextlib import closing
from datetime import date, datetime, timezone
from email import policy
from email.parser import BytesParser
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from tender_tracker.digest import select, signature
from tender_tracker.notices import keyword_matches, latest_versions
from tender_tracker.recipients import add_team_recipient, remove_team_recipient, team_recipients
from tender_tracker.runner import KIGALI, cli, open_state, run
from tender_tracker.world_bank import WorldBank


NOW = datetime(2026, 12, 3, 8, tzinfo=timezone.utc)


def row(notice_id="OP0048", *, day="2026-12-01", deadline="2026-12-12", title="Data survey", **fields):
    return {
        "id": notice_id,
        "bid_description": title,
        "project_ctry_name": "Rwanda",
        "project_id": "P100001",
        "bid_reference_no": "RW-DEPT-123-CS-QCBS",
        "notice_type": "Request for Expression of Interest",
        "notice_status": "Published",
        "submission_date": f"{day}T00:00:00Z",
        "submission_deadline_date": f"{deadline}T00:00:00Z",
        "submission_deadline_time": "17:00",
    } | fields


class ScreeningTests(unittest.TestCase):
    def test_retry_eventually_returns_or_raises(self):
        client = WorldBank("Group7 test")
        transient = URLError("temporary")
        with patch("tender_tracker.world_bank.time.sleep") as sleep, \
                patch.object(client, "_read_json", side_effect=[transient, transient, {"total": "0"}]) as read:
            self.assertEqual(client._get({}), {"total": "0"})
            self.assertEqual(read.call_count, 3)
            self.assertEqual([call.args[0] for call in sleep.call_args_list], [0.5, 2, 4])
        with patch("tender_tracker.world_bank.time.sleep"), \
                patch.object(client, "_read_json", side_effect=transient) as read:
            with self.assertRaises(URLError):
                client._get({})
            self.assertEqual(read.call_count, 3)
        forbidden = HTTPError("https://example.invalid", 403, "Forbidden", {}, None)
        with patch("tender_tracker.world_bank.time.sleep"), \
                patch.object(client, "_read_json", side_effect=forbidden) as read:
            with self.assertRaises(HTTPError):
                client._get({})
            self.assertEqual(read.call_count, 1)

    def test_keyword_boundaries_and_french(self):
        self.assertEqual(keyword_matches("Update of metadata"), ())
        self.assertEqual(keyword_matches("ÉVALUATION et enquête sur les données"),
                         ("evaluation", "données", "enquête"))

    def test_latest_version_can_shorten_deadline_or_close_tender(self):
        original = row()
        revision = row("OP0049", day="2026-12-02", deadline="2026-12-07")
        latest = latest_versions([revision, original, original], NOW.date())
        notice, = latest.values()
        self.assertEqual(notice.deadline, date(2026, 12, 7))
        self.assertEqual(notice.notice_id, "OP0049")
        closed = row("OP0050", day="2026-12-03", notice_type="Contract Award")
        latest = latest_versions([original, revision, closed], NOW.date())
        self.assertEqual(select(latest, date(2026, 12, 1), NOW, {}, {})[0], [])

    def test_old_version_cannot_replace_a_known_newer_version(self):
        older = latest_versions([row()], NOW.date())
        old_notice, = older.values()
        newer, = latest_versions([row("OP0050", day="2026-12-02")], NOW.date()).values()
        selected, _, _ = select(older, date(2026, 12, 1), NOW,
                                {newer.key: signature(newer)}, {newer.key: newer.version_order})
        self.assertEqual(selected, [])
        self.assertEqual(old_notice.key, newer.key)

    def test_deadline_evaluated_in_country_local_time(self):
        notice, = latest_versions([row(deadline="2026-12-03", submission_deadline_time="10:00")], NOW.date()).values()
        self.assertFalse(notice.is_open(NOW))  # 08:00 UTC is 10:00 in Rwanda.
        no_time, = latest_versions([row(deadline="2026-12-03", submission_deadline_time="")], NOW.date()).values()
        self.assertTrue(no_time.is_open(NOW))

    def test_api_pages_and_stops_after_cutoff(self):
        client = WorldBank("Group7 test")
        with patch.object(client, "_get", side_effect=[
            {"total": "3", "os": "0", "procnotices": [row("OP0050", day="2026-12-03")]},
            {"total": "3", "os": "1", "procnotices": [row("OP0049"), row("OP0048", day="2026-11-30")]},
        ]) as get:
            self.assertEqual([item["id"] for item in client.notices(since=date(2026, 12, 1))], ["OP0050", "OP0049"])
            self.assertEqual([call.args[0]["os"] for call in get.call_args_list], [0, 1])


class DeliveryTests(unittest.TestCase):
    def test_sidebar_recipient_is_saved_and_used_by_next_send(self):
        config = {
            "SMTP_USER": "sender@example.invalid",
            "SMTP_PASSWORD": "test-only",
            "TEAM_EMAILS": "group7@example.invalid",
        }
        today = datetime.now(KIGALI).date()
        notice = row(day=today.isoformat(), deadline="2099-12-12")
        with TemporaryDirectory() as temp, patch.object(WorldBank, "notices", return_value=iter([notice])), \
                patch("tender_tracker.runner.send_email") as send:
            state = Path(temp) / "state.db"
            open_state(state, True).close()
            self.assertEqual(team_recipients(config, state), ["group7@example.invalid"])
            for malformed in ("", "bad@", "one@example.com,two@example.com", "one@example.com\nCc: two@example.com"):
                with self.subTest(malformed=malformed), self.assertRaises(ValueError):
                    add_team_recipient(config, state, malformed)
            self.assertFalse(add_team_recipient(config, state, "GROUP7@example.invalid"))
            self.assertTrue(add_team_recipient(config, state, "member@example.invalid"))
            self.assertFalse(add_team_recipient(config, state, "MEMBER@example.invalid"))
            self.assertTrue(remove_team_recipient(config, state, "GROUP7@example.invalid"))
            self.assertFalse(remove_team_recipient(config, state, "group7@example.invalid"))
            args = cli(["--send", "--state-file", str(state), "--output-dir", temp])
            self.assertEqual(run(args, config=config), 1)
            self.assertEqual(send.call_args.args[2], ["member@example.invalid"])
            self.assertTrue(remove_team_recipient(config, state, "member@example.invalid"))
            self.assertEqual(team_recipients(config, state), [])
            self.assertTrue(add_team_recipient(config, state, "GROUP7@example.invalid"))
            self.assertEqual(team_recipients(config, state), ["group7@example.invalid"])

    def test_removing_from_legacy_database_preserves_other_saved_recipients(self):
        with TemporaryDirectory() as temp:
            state = Path(temp) / "state.db"
            with closing(sqlite3.connect(state)) as db, db:
                db.execute("CREATE TABLE email_recipients (address TEXT PRIMARY KEY COLLATE NOCASE)")
                db.executemany("INSERT INTO email_recipients VALUES (?)", [
                    ("first@example.invalid",), ("second@example.invalid",),
                ])
            self.assertTrue(remove_team_recipient({}, state, "first@example.invalid"))
            self.assertEqual(team_recipients({}, state), ["second@example.invalid"])

    def test_empty_digest_saves_outputs_and_state_without_smtp(self):
        config = {
            "SMTP_USER": "sender@example.invalid",
            "SMTP_PASSWORD": "test-only",
            "TEAM_EMAILS": "group7@example.invalid",
        }
        with TemporaryDirectory() as temp, patch.object(WorldBank, "notices", return_value=iter(())), \
                patch("tender_tracker.runner.send_email") as send:
            folder = Path(temp)
            state = folder / "state.db"
            args = cli(["--send", "--state-file", str(state), "--output-dir", temp])
            self.assertEqual(run(args, config=config), 0)
            send.assert_not_called()
            tender_path, = folder.glob("tenders_*.csv")
            self.assertEqual(list(csv.DictReader(io.StringIO(tender_path.read_text("utf-8-sig")))), [])
            counts_path, = folder.glob("countries_*.csv")
            counts = list(csv.DictReader(io.StringIO(counts_path.read_text("utf-8-sig"))))
            self.assertEqual(len(counts), 6)
            self.assertTrue(all(row["new_notices"] == row["updated_notices"] == "0" for row in counts))
            preview, = folder.glob("digest_*.eml")
            self.assertIn("0 new and 0 updated", preview.read_text())
            with closing(sqlite3.connect(state)) as db:
                self.assertEqual(db.execute("SELECT last_date FROM runs WHERE id = 1").fetchone(),
                                 (datetime.now(KIGALI).date().isoformat(),))

    def test_test_email_never_uses_team_recipients_or_production_state(self):
        with TemporaryDirectory() as temp, patch.dict(os.environ, {
            "SMTP_USER": "sender@example.invalid", "SMTP_PASSWORD": "test-only",
            "TEAM_EMAILS": "group7@example.invalid",
        }), patch.object(WorldBank, "notices") as source, patch("tender_tracker.runner.send_email") as send:
            db = Path(temp) / "state.db"
            args = cli(["--test-email", "--output-dir", temp, "--state-file", str(db)])
            self.assertEqual(run(args), 0)
            self.assertEqual(send.call_args.args[2], ["sender@example.invalid"])
            self.assertIn("SMTP test", send.call_args.args[0]["Subject"])
            source.assert_not_called()
            self.assertFalse(db.exists())

    def test_repeat_amendment_and_smtp_failure(self):
        today = datetime.now(KIGALI).date()
        observed = [row(day=today.isoformat(), deadline="2099-12-12")]
        with TemporaryDirectory() as temp, patch.dict(os.environ, {
            "SMTP_USER": "sender@example.invalid", "SMTP_PASSWORD": "test-only",
            "TEAM_EMAILS": "group7@example.invalid",
        }), patch.object(WorldBank, "notices", side_effect=lambda **_: iter(observed)), \
                patch("tender_tracker.runner.send_email") as send:
            folder = Path(temp)
            args = cli(["--since", today.isoformat(), "--state-file", str(folder / "state.db"),
                        "--output-dir", str(folder), "--send"])
            send.side_effect = smtplib.SMTPException("simulated SMTP failure")
            with self.assertRaises(smtplib.SMTPException):
                run(args)
            send.side_effect = None
            run(args)
            self.assertEqual(run(args), 1)
            self.assertEqual(send.call_count, 3)
            repeated = send.call_args.args[0]
            self.assertIn("Rwanda: 0 new, 0 updated, 1 unchanged", repeated.get_body().get_content())
            attachment, = repeated.iter_attachments()
            self.assertIn(b",unchanged", attachment.get_payload(decode=True))
            observed[0] = row(day=today.isoformat(), deadline="2099-12-13")
            run(args)
            emails = [call.args[0] for call in send.call_args_list]
            self.assertEqual(len(emails), 4)
            for email, expected in zip(emails, ["1 new, 0 updated", "1 new, 0 updated", "0 new, 0 updated", "0 new, 1 updated"]):
                self.assertIn(f"Rwanda: {expected}", email.get_body().get_content())
            for path in folder.glob("*.eml"):
                self.assertEqual(BytesParser(policy=policy.default).parsebytes(path.read_bytes())["To"], "group7@example.invalid")
            attachment, = emails[-1].iter_attachments()
            records = list(csv.DictReader(io.StringIO(attachment.get_payload(decode=True).decode("utf-8-sig"))))
            self.assertEqual(records[0]["digest_status"], "updated")
            self.assertEqual(records[0]["deadline_date"], "2099-12-13")


if __name__ == "__main__":
    unittest.main()
