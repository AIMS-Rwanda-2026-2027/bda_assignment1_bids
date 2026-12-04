"""Manage the configured team list and its saved changes."""

import sqlite3
from contextlib import closing
from email.errors import HeaderParseError
from email.headerregistry import Address


def team_recipients(config, state_file):
    if not state_file.exists():
        return read_team_recipients(config)
    with closing(sqlite3.connect(state_file, timeout=10)) as db, db:
        db.execute("BEGIN")
        return read_team_recipients(config, db)


def read_team_recipients(config, db=None):
    configured = [value.strip() for value in config.get("TEAM_EMAILS", "").split(",") if value.strip()]
    recipients = {address.casefold(): address for address in configured}
    if db is not None:
        columns = {row[1] for row in db.execute("PRAGMA table_info(email_recipients)")}
        if columns:
            # Earlier databases stored only additions, so all their saved addresses are active.
            active_column = "enabled" if "enabled" in columns else "1"
            for address, enabled in db.execute(
                f"SELECT address, {active_column} FROM email_recipients ORDER BY address COLLATE NOCASE"
            ):
                if enabled:
                    recipients[address.casefold()] = address
                else:
                    recipients.pop(address.casefold(), None)
    return list(recipients.values())


def add_team_recipient(config, state_file, address):
    address = address.strip()
    try:
        parsed = Address(addr_spec=address)
    except (ValueError, IndexError, HeaderParseError):
        raise ValueError("Enter one email address.") from None
    if not (parsed.username and parsed.domain and parsed.addr_spec == address):
        raise ValueError("Enter one email address.")
    return _set_recipient_enabled(config, state_file, address, enabled=True)


def remove_team_recipient(config, state_file, address):
    return _set_recipient_enabled(config, state_file, address, enabled=False)


def _set_recipient_enabled(config, state_file, address, *, enabled):
    state_file.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(state_file, timeout=10)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        current = {item.casefold(): item for item in read_team_recipients(config, db)}
        key = address.casefold()
        if (key in current) == enabled:
            return False
        db.execute("""CREATE TABLE IF NOT EXISTS email_recipients (
            address TEXT PRIMARY KEY COLLATE NOCASE, enabled INTEGER NOT NULL DEFAULT 1
        )""")
        if "enabled" not in {row[1] for row in db.execute("PRAGMA table_info(email_recipients)")}:
            db.execute("ALTER TABLE email_recipients ADD COLUMN enabled INTEGER NOT NULL DEFAULT 1")
        saved = {item.casefold(): item for item, in db.execute("SELECT address FROM email_recipients")}
        db.execute("""INSERT INTO email_recipients (address, enabled) VALUES (?, ?)
            ON CONFLICT(address) DO UPDATE SET enabled = excluded.enabled
        """, (saved.get(key, current.get(key, address)), enabled))
        return True
