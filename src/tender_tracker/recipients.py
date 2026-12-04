"""Combine configured team addresses with additions saved in the tracker database."""

import sqlite3
from contextlib import closing
from email.errors import HeaderParseError
from email.headerregistry import Address


def team_recipients(config, state_file):
    configured = [value.strip() for value in config.get("TEAM_EMAILS", "").split(",") if value.strip()]
    if state_file.exists():
        with closing(sqlite3.connect(state_file, timeout=10)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'email_recipients'").fetchone():
                configured.extend(address for address, in db.execute(
                    "SELECT address FROM email_recipients ORDER BY address COLLATE NOCASE"
                ))
    return list({address.casefold(): address for address in configured}.values())


def add_team_recipient(config, state_file, address):
    address = address.strip()
    try:
        parsed = Address(addr_spec=address)
    except (ValueError, IndexError, HeaderParseError):
        raise ValueError("Enter one email address.") from None
    if not (parsed.username and parsed.domain and parsed.addr_spec == address):
        raise ValueError("Enter one email address.")
    if address.casefold() in {item.casefold() for item in team_recipients(config, state_file)}:
        return False

    state_file.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(state_file, timeout=10)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS email_recipients (address TEXT PRIMARY KEY COLLATE NOCASE)")
        return db.execute("INSERT OR IGNORE INTO email_recipients VALUES (?)", (address,)).rowcount == 1
