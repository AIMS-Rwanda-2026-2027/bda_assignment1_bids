"""Write the digest and build its email from the same country counts."""

import csv
import hashlib
import json
import os
import smtplib
import ssl
from collections import Counter
from dataclasses import asdict
from email.message import EmailMessage
from email.policy import SMTP
from io import StringIO
from pathlib import Path
from tempfile import NamedTemporaryFile

from .notices import Notice, keyword_matches
from .world_bank import COUNTRIES

CSV_FIELDS = (
    "notice_id", "title", "notice_type", "country", "project_name", "project_id",
    "buyer", "category", "publication_date", "deadline_date", "deadline_time_local",
    "deadline_utc_offset", "url", "bid_reference", "matched_keywords", "digest_status",
)
COUNTRY_FIELDS = ("country", "new_notices", "updated_notices")
SMTP_REQUIRED = ("SMTP_USER", "SMTP_PASSWORD", "TEAM_EMAILS")


def signature(notice: Notice) -> str:
    value = json.dumps(asdict(notice), sort_keys=True, default=str)
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def select(notices, start, now, delivered, latest_seen, *, include_unchanged=False):
    matches = []
    in_scope = open_count = 0
    for key, notice in notices.items():
        previous = delivered.get(key)
        if notice.published < start and previous is None:
            continue
        if key in latest_seen and notice.version_order < latest_seen[key]:
            continue
        in_scope += 1
        if not notice.is_open(now):
            continue
        open_count += 1
        keywords = keyword_matches(notice.title)
        if not keywords:
            continue
        fingerprint = signature(notice)
        if previous != fingerprint:
            matches.append((notice, keywords, "updated" if previous else "new", fingerprint))
        elif include_unchanged and notice.published >= start:
            matches.append((notice, keywords, "unchanged", fingerprint))
    matches.sort(key=lambda item: (item[0].deadline_at(), item[0].country, item[0].notice_id))
    return matches, in_scope, open_count


def atomic_write(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
        except BaseException:
            stream.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def csv_bytes(fields, rows) -> bytes:
    stream = StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(fields)
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8-sig")


def tender_rows(matches):
    return [
        (
            n.notice_id, n.title, n.notice_type, n.country, n.project_name, n.project_id,
            n.buyer, n.category, n.published, n.deadline, n.deadline_time,
            n.deadline_at().strftime("%z"), n.url, n.bid_reference, ", ".join(words), status,
        )
        for n, words, status, _ in matches
    ]


def write_digest(matches, directory, tag, start, as_of, sender, recipients, *, test=False):
    counts = Counter((notice.country, status) for notice, _, status, _ in matches)
    summary = [
        (country, counts[country, "new"], counts[country, "updated"])
        for country in COUNTRIES.values()
    ]
    csv_path = directory / f"tenders_{tag}.csv"
    csv_data = csv_bytes(CSV_FIELDS, tender_rows(matches))
    atomic_write(csv_path, csv_data)
    atomic_write(directory / f"countries_{tag}.csv", csv_bytes(COUNTRY_FIELDS, summary))

    email = EmailMessage(policy=SMTP)
    email["From"] = sender
    email["To"] = ", ".join(recipients)
    email["Subject"] = f"Group 7 Tender Tracker | {as_of}"
    unchanged = sum(count for (_, status), count in counts.items() if status == "unchanged")
    lines = [
        f"World Bank procurement digest for {start} through {as_of} (Kigali dates).",
        f"{sum(row[1] for row in summary)} new and {sum(row[2] for row in summary)} updated open matches.",
        *([f"{unchanged} unchanged open matches."] if unchanged else []),
        "",
        *(f"{country}: {new} new, {updated} updated"
          + (f", {counts[country, 'unchanged']} unchanged" if counts[country, "unchanged"] else "")
          for country, new, updated in summary),
        "",
        "The attachment is sorted by deadline. Verify details at the linked notice before bidding.",
        "Source: World Bank Procurement Notices API, https://search.worldbank.org/api/v2/procnotices",
    ]
    if test:
        email.replace_header("Subject", f"Group 7 Tender Tracker | SMTP test | {as_of}")
        lines.insert(0, "Delivery test. This message contains a header-only CSV and does not record a tracker run.")
    email.set_content("\n".join(lines))
    email.add_attachment(csv_data, maintype="text", subtype="csv", filename=csv_path.name)
    atomic_write(directory / f"digest_{tag}.eml", email.as_bytes())
    return email


def load_env(path):
    values = {}
    if path.is_file():
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            key, separator, value = line.partition("=")
            if not separator or not key.strip().isidentifier():
                raise ValueError(f"Invalid .env setting on line {number}")
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            values[key.strip()] = value
    return values | os.environ


def missing_email_settings(config, recipients):
    return [name for name in SMTP_REQUIRED
            if not (recipients if name == "TEAM_EMAILS" else config.get(name, "").strip())]


def send_email(email, config, recipients):
    host = config.get("SMTP_HOST", "smtp.gmail.com")
    port = int(config.get("SMTP_PORT", 465))
    context = ssl.create_default_context()
    client = smtplib.SMTP(host, port, timeout=30) if port == 587 else smtplib.SMTP_SSL(
        host, port, timeout=30, context=context,
    )
    with client:
        if port == 587:
            client.starttls(context=context)
        client.login(config["SMTP_USER"], config["SMTP_PASSWORD"])
        refused = client.send_message(email, to_addrs=recipients)
        if refused:
            raise RuntimeError(f"SMTP refused {len(refused)} recipient(s). Check the team addresses.")
