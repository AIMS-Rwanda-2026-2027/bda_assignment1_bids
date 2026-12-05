"""The sidebar's private controls for the live email digest."""

import hashlib
import hmac
import logging
import sqlite3
from datetime import datetime, timedelta

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from tender_tracker.digest import load_env, missing_email_settings
from tender_tracker.recipients import add_team_recipient, remove_team_recipient, team_recipients
from tender_tracker.runner import KIGALI, cli, run

ADMIN_SESSION = "tt_email_admin"


def email_settings(env_file):
    config = load_env(env_file)
    try:
        hosted = st.secrets.get("email", {})
    except StreamlitSecretNotFoundError:
        hosted = {}
    return config | {key: str(value) for key, value in hosted.items()}


def show_email_sender(root, *, live_days=None):
    env_file = root / ".env"
    state_file = root / ".state" / "tracker.sqlite3"
    try:
        config = email_settings(env_file)
    except (OSError, ValueError, AttributeError):
        st.caption("Check the email settings.")
        return
    password = config.get("EMAIL_ADMIN_PASSWORD", "").encode("utf-8")
    if not password:
        st.session_state.pop(ADMIN_SESSION, None)
        st.caption("Email sender is disabled.")
        return

    fingerprint = hashlib.sha256(password).digest()
    if st.session_state.get(ADMIN_SESSION) != fingerprint:
        with st.form("tt_email_unlock", clear_on_submit=True, border=False):
            entered = st.text_input("Admin passcode", type="password")
            unlock = st.form_submit_button("Unlock", width="stretch")
        if unlock:
            if hmac.compare_digest(entered.encode("utf-8"), password):
                st.session_state[ADMIN_SESSION] = fingerprint
                st.rerun()
            st.error("Incorrect passcode.")
        return

    if st.button("Lock", key="tt_email_lock", width="stretch"):
        st.session_state.pop(ADMIN_SESSION, None)
        st.rerun()

    sender = config.get("SMTP_FROM") or config.get("SMTP_USER")
    if sender:
        st.text(f"From  {sender}")
    with st.form("tt_email_add", clear_on_submit=True, border=False):
        address = st.text_input("Recipient email")
        add = st.form_submit_button("Add recipient", width="stretch")
    try:
        if add:
            if add_team_recipient(config, state_file, address):
                st.success("Recipient added.")
            else:
                st.info("Already on the list.")
    except ValueError as error:
        st.error(str(error))
    except (OSError, sqlite3.Error):
        st.error("Could not save the recipient.")

    try:
        recipients = team_recipients(config, state_file)
    except (OSError, sqlite3.Error):
        st.error("Could not load the recipients.")
        return
    st.caption(f"Recipients ({len(recipients)})")
    for recipient in recipients:
        st.text(recipient)
    if st.session_state.pop("tt_email_removed", False):
        st.success("Recipient removed.")
    if recipients:
        selected = st.selectbox("Recipient to remove", recipients, index=None, key="tt_email_remove_choice")
        remove = st.button("Remove recipient", key="tt_email_remove", width="stretch", disabled=selected is None)
        if remove and selected is not None:
            try:
                remove_team_recipient(config, state_file, selected)
            except (OSError, sqlite3.Error):
                st.error("Could not remove the recipient.")
            else:
                st.session_state["tt_email_removed"] = True
                st.rerun()
    else:
        st.caption("Add a recipient to send a digest.")
    missing = missing_email_settings(config, recipients)
    if "SMTP_USER" in missing or "SMTP_PASSWORD" in missing:
        st.caption("SMTP credentials required.")
    if st.button("Send live digest", key="tt_email_send", type="primary", width="stretch", disabled=bool(missing)):
        flags = ["--send", "--env-file", str(env_file), "--state-file", str(state_file),
                 "--output-dir", str(root / "outputs")]
        if live_days is not None:
            start = datetime.now(KIGALI).date() - timedelta(days=live_days - 1)
            flags.extend(["--since", start.isoformat()])
        args = cli(flags)
        with st.spinner("Collecting and sending…"):
            try:
                match_count = run(args, config=config)
            except (OSError, ValueError, RuntimeError, KeyError, sqlite3.Error) as error:
                logging.error("Dashboard digest failed (%s).", type(error).__name__)
                st.error("Digest failed. Check the server log before retrying.")
            else:
                if match_count:
                    st.success(f"Digest sent with {match_count} {'notice' if match_count == 1 else 'notices'}.")
                else:
                    st.info("No open matches. No email sent.")
