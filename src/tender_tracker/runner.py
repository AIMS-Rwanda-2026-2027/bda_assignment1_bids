"""Run the tracker with settings from the CLI or dashboard."""

import argparse
import logging
import smtplib
import sqlite3
from contextlib import closing
from datetime import date, datetime, time, timedelta, timezone
from itertools import chain
from pathlib import Path

from .digest import load_env, missing_email_settings, select, send_email, write_digest
from .notices import latest_versions
from .recipients import read_team_recipients, team_recipients
from .world_bank import WorldBank

KIGALI = timezone(timedelta(hours=2), "CAT")
LOOKBACK_DAYS = 7
DEFAULT_USER_AGENT = "AIMS-Rwanda-BDA-Group7-TenderTracker/1.0"


def cli(argv):
    parser = argparse.ArgumentParser(description="Collect and email open World Bank tenders for data work.")
    parser.add_argument("--since", type=date.fromisoformat, help="first included publication date (YYYY-MM-DD)")
    parser.add_argument("--as-of", type=date.fromisoformat, help="replay through this Kigali date (requires --since)")
    parser.add_argument("--output-dir", type=Path, default=Path("outputs"))
    parser.add_argument("--state-file", type=Path, default=Path(".state/tracker.sqlite3"))
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--send", action="store_true", help="send via SMTP and save the successful run")
    mode.add_argument("--track", action="store_true", help="save the run locally without sending an email")
    mode.add_argument("--check-email-config", action="store_true", help="check required SMTP settings locally")
    mode.add_argument("--test-email", action="store_true", help="send one test email to SMTP_USER without changing delivery history")
    args = parser.parse_args(argv)
    if args.as_of and (not args.since or args.send or args.track or args.check_email_config or args.test_email):
        parser.error("--as-of requires --since and runs as a stateless preview")
    return args


def open_state(path, track):
    if track:
        path.parent.mkdir(parents=True, exist_ok=True)
    location = path if path is not None and (path.exists() or track) else ":memory:"
    db = sqlite3.connect(location, timeout=10)
    db.execute("CREATE TABLE IF NOT EXISTS delivered (tender_key TEXT PRIMARY KEY, signature TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS runs (id INTEGER PRIMARY KEY, last_date TEXT NOT NULL)")
    db.execute("""CREATE TABLE IF NOT EXISTS latest_seen (
        tender_key TEXT PRIMARY KEY, published TEXT NOT NULL, op_number INTEGER NOT NULL, notice_id TEXT NOT NULL
    )""")
    return db


def collect(args, client, db, now):
    as_of = now.date()
    if args.as_of:
        return args.since, {}, client.notices(since=args.since)
    last_run = db.execute("SELECT last_date FROM runs WHERE id = 1").fetchone()
    if last_run and date.fromisoformat(last_run[0]) > as_of:
        raise ValueError("Last successful run is later than this run. Check the system clock.")
    anchor = date.fromisoformat(last_run[0]) if last_run else as_of
    start = args.since or anchor - timedelta(days=LOOKBACK_DAYS - 1)
    delivered = dict(db.execute("SELECT tender_key, signature FROM delivered"))
    recent = client.notices(since=start)
    if not delivered:
        return start, delivered, recent
    # Refresh open tenders with older publication dates, including in-place deadline amendments.
    # One day of lead time covers the date boundary across all six local time zones.
    active = client.notices(deadline_from=as_of - timedelta(days=1))
    return start, delivered, chain(recent, active)


def check_email_settings(args, config, recipients):
    missing = missing_email_settings(config, recipients)
    if missing:
        raise ValueError(f"Missing email settings in {args.env_file} or the environment: {', '.join(missing)}")


def run(args, *, config=None):
    """Run the selected mode and return the number of digest matches."""
    if config is None:
        config = load_env(args.env_file)
    sender = config.get("SMTP_FROM") or config.get("SMTP_USER") or "tender-tracker@example.invalid"
    recipients = []
    if args.test_email:
        login = config.get("SMTP_USER", "").strip()
        if "@" not in login or any(char.isspace() for char in login):
            raise ValueError("--test-email requires SMTP_USER to be the sender's email address")
        recipients = [login]
    elif args.check_email_config:
        recipients = team_recipients(config, args.state_file)
    if args.check_email_config or args.test_email:
        check_email_settings(args, config, recipients)
    if args.check_email_config:
        logging.info("Required email settings are present for %d recipient(s). SMTP has not been contacted.", len(recipients))
        return 0
    if args.test_email:
        now = datetime.now(KIGALI)
        tag = now.strftime("%Y-%m-%d_%H%M%S_%f")
        email = write_digest([], args.output_dir, tag, now.date(), now.date(), sender, recipients, test=True)
        send_email(email, config, recipients)
        logging.info("SMTP accepted the test digest for the login mailbox.")
        return 0
    if args.as_of:
        sender = "tender-tracker@example.invalid"
    now = datetime.combine(args.as_of, time.max, KIGALI) if args.as_of else datetime.now(KIGALI)
    if args.since and args.since > now.date():
        raise ValueError("--since must be on or before the run date")
    tracking = args.send or args.track
    client = WorldBank(config.get("TRACKER_USER_AGENT") or DEFAULT_USER_AGENT)
    state_path = None if args.as_of else args.state_file
    with closing(open_state(state_path, tracking)) as db, db:
        if tracking:
            db.execute("BEGIN IMMEDIATE")
        if not args.as_of:
            recipients = read_team_recipients(config, db)
        if args.send:
            check_email_settings(args, config, recipients)
        start, delivered, rows = collect(args, client, db, now)
        notices = latest_versions(rows, now.date())
        latest_seen = {
            key: (date.fromisoformat(published), number, notice_id)
            for key, published, number, notice_id in db.execute("SELECT * FROM latest_seen")
        }
        matches, in_scope, open_count = select(
            notices, start, now, delivered, latest_seen, include_unchanged=not args.track,
        )
        tag = f"{start}_to_{args.as_of}" if args.as_of else now.strftime("%Y-%m-%d_%H%M%S_%f")
        email = write_digest(
            matches, args.output_dir, tag, start, now.date(), sender, recipients or ["group7@example.invalid"],
        )
        if args.send and matches:
            send_email(email, config, recipients)
        if tracking:
            db.executemany(
                "INSERT OR REPLACE INTO delivered (tender_key, signature) VALUES (?, ?)",
                ((notice.key, fingerprint) for notice, _, _, fingerprint in matches),
            )
            tracked_keys = delivered.keys() | {notice.key for notice, _, _, _ in matches}
            db.executemany(
                "INSERT OR REPLACE INTO latest_seen VALUES (?, ?, ?, ?)",
                ((key, *notice.version_order) for key, notice in notices.items()
                 if key in tracked_keys and (key not in latest_seen or notice.version_order > latest_seen[key])),
            )
            db.execute("INSERT OR REPLACE INTO runs VALUES (1, ?)", (now.date().isoformat(),))
    logging.info("%s through %s | %d latest notices, %d open, %d digest matches | %s",
                 start, now.date(), in_scope, open_count, len(matches), args.output_dir)
    if args.send and not matches:
        logging.info("No open matches. Skipped email.")
    return len(matches)


def main(argv=None):
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = cli(argv)
    try:
        run(args)
    except (OSError, ValueError, RuntimeError, KeyError, sqlite3.Error, smtplib.SMTPException) as error:
        logging.error("Run failed: %s", error)
        return 1
    return 0
