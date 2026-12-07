"""One-way, read-only Salesforce synchronization (FR-Extraction-03). Standard library only in this part.

The client can only issue GET. Records are screened for Level 1 data before they go anywhere: a record that
contains it is discarded and flagged by its Salesforce ID (never by content). Manual refreshes obey a cooldown and
every run obeys the daily call budget. Error codes are short words that never carry URLs, tokens or record text.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Iterable

from otd.level1 import scan_fields
from otd.tracking import is_valid_tracking_code

USER_AGENT = "otd-prototype/0.1"
TIMEOUT_SECONDS = 10
MAX_PAGES = 50
CONTACTS_PATH = "/api/v1/contacts"
DISCLOSURES_PATH = "/api/v1/disclosures"
_WELLSPRING_RE = re.compile(r"[A-Z0-9][A-Z0-9-]{3,38}[A-Z0-9]")


class SyncError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class SfdcClient:
    """GET-only client. There is deliberately no way to choose another HTTP method."""

    def __init__(self, base_url: str, token: str, *, timeout: int = TIMEOUT_SECONDS, max_pages: int = MAX_PAGES):
        self._base, self._token, self._timeout, self._max_pages = base_url.rstrip("/"), token, timeout, max_pages
        self.calls = 0

    def _get_json(self, path: str) -> Any:
        self.calls += 1
        req = urllib.request.Request(self._base + path, method="GET", headers={
            "Authorization": f"Bearer {self._token}", "Accept": "application/json", "User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:  # noqa: S310 (configured URL)
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise SyncError("unauthorized" if exc.code in (401, 403) else "http_error") from None
        except (urllib.error.URLError, OSError):
            raise SyncError("unreachable") from None
        except ValueError:
            raise SyncError("bad_reply") from None

    def fetch_all(self, path: str) -> list:
        records: list = []
        for _ in range(self._max_pages):
            data = self._get_json(path)
            if not isinstance(data, dict) or not isinstance(data.get("records"), list):
                raise SyncError("bad_reply")
            records.extend(data["records"])
            nxt = data.get("next")
            if nxt is None:
                return records
            if not isinstance(nxt, str) or not nxt.startswith("/api/"):
                raise SyncError("bad_reply")
            path = nxt
        raise SyncError("too_many_pages")


def is_valid_wellspring_id(value: Any) -> bool:
    return isinstance(value, str) and bool(_WELLSPRING_RE.fullmatch(value))


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _sf_id(record: Any):
    return record.get("salesforce_id") if isinstance(record, dict) and isinstance(record.get("salesforce_id"), str) else None


def _has_level1(record: dict) -> bool:
    return scan_fields({k: v for k, v in record.items() if isinstance(v, str)}).blocked


def _flag(sf_id, object_type: str, reason: str) -> dict:
    return {"sf_id": sf_id, "object_type": object_type, "reason": reason}


def classify_contacts(records: Iterable[Any]):
    """Return (clean contacts, flags). Discards Level 1 or malformed records; flags carry the Salesforce ID only."""
    clean, flags = [], []
    for rec in records:
        sf_id = _sf_id(rec)
        if sf_id is None or not _text(sf_id) or not _text(rec.get("name")):
            flags.append(_flag(sf_id, "contact", "malformed"))
        elif _has_level1(rec):
            flags.append(_flag(sf_id, "contact", "level1_data"))
        else:
            clean.append({"sf_id": sf_id, "name": _text(rec.get("name")), "email": _text(rec.get("email")).lower(),
                          "account_name": _text(rec.get("account_name"))})
    return clean, flags


def classify_disclosures(records: Iterable[Any]):
    """Return (clean {sf_id, tracking_code, wellspring_id}, flags). Blank IDs are simply still pending."""
    candidates, flags = [], []
    for rec in records:
        sf_id = _sf_id(rec)
        if sf_id is None or not isinstance(rec.get("tracking_code"), str):
            flags.append(_flag(sf_id, "disclosure", "malformed"))
        elif _has_level1(rec):
            flags.append(_flag(sf_id, "disclosure", "level1_data"))
        elif not is_valid_tracking_code(rec["tracking_code"]):
            flags.append(_flag(sf_id, "disclosure", "invalid_tracking_code"))
        elif not _text(rec.get("wellspring_id")):
            continue
        elif not is_valid_wellspring_id(rec["wellspring_id"]):
            flags.append(_flag(sf_id, "disclosure", "invalid_wellspring_id"))
        else:
            candidates.append({"sf_id": sf_id, "tracking_code": rec["tracking_code"],
                               "wellspring_id": rec["wellspring_id"]})
    counts: dict = {}
    for c in candidates:
        counts[c["wellspring_id"]] = counts.get(c["wellspring_id"], 0) + 1
    clean = []
    for c in candidates:
        if counts[c["wellspring_id"]] > 1:
            flags.append(_flag(c["sf_id"], "disclosure", "duplicate_wellspring_id"))
        else:
            clean.append(c)
    return clean, flags


@dataclass(frozen=True)
class StartDecision:
    allowed: bool
    reason: str = ""      # "", cooldown, budget_exhausted, invalid_trigger
    retry_after: int = 0  # seconds, for cooldown


def decide_start(*, trigger: str, now: datetime, last_started_at, calls_today: int, cooldown_seconds: int,
                 daily_budget: int, expected_calls: int) -> StartDecision:
    if trigger not in ("manual", "scheduled"):
        return StartDecision(False, "invalid_trigger")
    if calls_today + expected_calls > daily_budget:
        return StartDecision(False, "budget_exhausted")
    if trigger == "manual" and last_started_at is not None:
        elapsed = (now - last_started_at).total_seconds()
        if elapsed < cooldown_seconds:
            return StartDecision(False, "cooldown", math.ceil(cooldown_seconds - elapsed))
    return StartDecision(True)


# ---- database sync ----------------------------------------------------------------------------
LOCK_NAME = "otd_sfdc_sync"
EXPECTED_CALLS = 2  # one page each for contacts and disclosures, at minimum
_SAFE_ID = re.compile(r"[A-Za-z0-9_-]{1,40}")


@dataclass(frozen=True)
class SyncResult:
    status: str                # ok, failed, refused
    reason: str = ""
    retry_after: int = 0
    calls: int = 0
    matters_updated: int = 0
    contacts_cached: int = 0
    flags: int = 0


def _midnight(now: datetime) -> datetime:
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def _finish(cur, run_id, now, status, reason, calls, updated=0, cached=0, flags=0):
    cur.execute("UPDATE sync_run SET status = %s, reason = %s, finished_at = %s, calls_made = %s, "
                "matters_updated = %s, contacts_cached = %s, flags_raised = %s WHERE run_id = %s",
                (status, reason or None, now, calls, updated, cached, flags, run_id))


def _apply(cur, run_id, now, contacts, disclosures, flags):
    """Write the cleaned records. Runs inside one transaction. Returns (matters_updated, contacts_cached)."""
    flags = list(flags)
    discarded = [f["sf_id"] for f in flags if f["object_type"] == "contact" and f["sf_id"]]
    for sf_id in discarded:
        if _SAFE_ID.fullmatch(sf_id):
            cur.execute("DELETE FROM crm_contact WHERE sf_id = %s", (sf_id,))
    cached = 0
    for c in contacts:
        if not _SAFE_ID.fullmatch(c["sf_id"]):
            flags.append(_flag(None, "contact", "malformed"))
            continue
        cur.execute("INSERT INTO crm_contact (sf_id, name, email, account_name, synced_at) VALUES (%s, %s, %s, %s, %s) "
                    "ON DUPLICATE KEY UPDATE name = VALUES(name), email = VALUES(email), "
                    "account_name = VALUES(account_name), synced_at = VALUES(synced_at)",
                    (c["sf_id"], c["name"][:200], c["email"][:254] or None, c["account_name"][:200] or None, now))
        cached += 1
    updated = 0
    for d in disclosures:
        cur.execute("SELECT wellspring_id FROM matter WHERE tracking_code = %s", (d["tracking_code"],))
        row = cur.fetchone()
        if row is None:
            flags.append(_flag(d["sf_id"], "disclosure", "no_matching_matter"))
        elif row[0] is not None and row[0] != d["wellspring_id"]:
            flags.append(_flag(d["sf_id"], "disclosure", "wellspring_conflict"))
        elif row[0] == d["wellspring_id"]:
            cur.execute("UPDATE matter SET wellspring_synced_at = %s WHERE tracking_code = %s",
                        (now, d["tracking_code"]))
        else:
            try:
                cur.execute("UPDATE matter SET wellspring_id = %s, wellspring_synced_at = %s "
                            "WHERE tracking_code = %s AND wellspring_id IS NULL",
                            (d["wellspring_id"], now, d["tracking_code"]))
                updated += 1
            except Exception as exc:  # another matter already holds this ID (unique key): flag, do not apply
                if exc.args and exc.args[0] == 1062:
                    flags.append(_flag(d["sf_id"], "disclosure", "duplicate_wellspring_id"))
                else:
                    raise
    seen = set()
    for f in flags:
        sf_id = f["sf_id"] if isinstance(f["sf_id"], str) and _SAFE_ID.fullmatch(f["sf_id"]) else "unknown"
        key = (sf_id, f["object_type"], f["reason"])
        if key in seen:
            continue
        seen.add(key)
        cur.execute("INSERT INTO sync_flag (run_id, sf_id, object_type, reason, first_seen_at, last_seen_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s) ON DUPLICATE KEY UPDATE run_id = VALUES(run_id), "
                    "last_seen_at = VALUES(last_seen_at), resolved_at = NULL",
                    (run_id, *key, now, now))
    cur.execute("UPDATE sync_flag SET resolved_at = %s WHERE resolved_at IS NULL AND run_id <> %s", (now, run_id))
    return updated, cached, len(seen)


def run_sync(conn, client, settings, trigger: str, *, now: datetime = None, actor_user_id: str = None) -> SyncResult:
    """One read-only sync pass: single-flight lock, cooldown and budget checks, GET-only fetch, screened apply."""
    now = now or datetime.utcnow()
    with conn.cursor() as cur:
        cur.execute("SELECT GET_LOCK(%s, 0)", (LOCK_NAME,))
        if cur.fetchone()[0] != 1:
            return SyncResult("refused", "already_running")
    try:
        return _run_locked(conn, client, settings, trigger, now, actor_user_id)
    finally:
        with conn.cursor() as cur:
            cur.execute("SELECT RELEASE_LOCK(%s)", (LOCK_NAME,))
            cur.fetchone()


def _run_locked(conn, client, settings, trigger, now, actor_user_id) -> SyncResult:
    with conn.cursor() as cur:
        cur.execute("SELECT MAX(started_at) FROM sync_run WHERE status <> 'refused' AND started_at <= %s", (now,))
        last = cur.fetchone()[0]
        cur.execute("SELECT COALESCE(SUM(calls_made), 0) FROM sync_run WHERE status <> 'refused' "
                    "AND started_at >= %s AND started_at < %s", (_midnight(now), _midnight(now) + timedelta(days=1)))
        calls_today = int(cur.fetchone()[0])
        decision = decide_start(trigger=trigger, now=now, last_started_at=last, calls_today=calls_today,
                                cooldown_seconds=settings.sync_manual_cooldown_seconds,
                                daily_budget=settings.sync_daily_call_budget, expected_calls=EXPECTED_CALLS)
        if not decision.allowed:
            if trigger in ("manual", "scheduled"):
                cur.execute("INSERT INTO sync_run (trigger_type, status, reason, started_at, finished_at, started_by) "
                            "VALUES (%s, 'refused', %s, %s, %s, %s)",
                            (trigger, decision.reason, now, now, actor_user_id))
            conn.commit()
            return SyncResult("refused", decision.reason, decision.retry_after)
        cur.execute("INSERT INTO sync_run (trigger_type, status, started_at, started_by) VALUES (%s, 'running', %s, %s)",
                    (trigger, now, actor_user_id))
        run_id = cur.lastrowid
    conn.commit()
    try:
        contacts_raw = client.fetch_all(CONTACTS_PATH)
        disclosures_raw = client.fetch_all(DISCLOSURES_PATH)
    except SyncError as exc:
        with conn.cursor() as cur:
            _finish(cur, run_id, now, "failed", exc.code, client.calls)
        conn.commit()
        return SyncResult("failed", exc.code, calls=client.calls)
    contacts, contact_flags = classify_contacts(contacts_raw)
    disclosures, disclosure_flags = classify_disclosures(disclosures_raw)
    try:
        conn.begin()
        with conn.cursor() as cur:
            updated, cached, flag_count = _apply(cur, run_id, now, contacts, disclosures,
                                                 contact_flags + disclosure_flags)
            _finish(cur, run_id, now, "ok", "", client.calls, updated, cached, flag_count)
            cur.execute("INSERT INTO audit_log (actor_user_id, action_type, entity_type, entity_id) "
                        "VALUES (%s, %s, 'sync_run', %s)",
                        (actor_user_id, "sync_manual_refresh" if trigger == "manual" else "sync_scheduled_run",
                         str(run_id)))
        conn.commit()
    except Exception:
        conn.rollback()
        with conn.cursor() as cur:
            _finish(cur, run_id, now, "failed", "db_error", client.calls)
        conn.commit()
        return SyncResult("failed", "db_error", calls=client.calls)
    return SyncResult("ok", calls=client.calls, matters_updated=updated, contacts_cached=cached, flags=flag_count)


REASON_TEXT = {
    "level1_data": "Contained Level 1 data, so it was discarded. Fix the record in Salesforce.",
    "malformed": "Record was incomplete or in an unexpected shape, so it was skipped.",
    "invalid_tracking_code": "Tracking code is not in the YEAR-FACUL-ZZZZ format.",
    "invalid_wellspring_id": "Wellspring ID is not in a valid format, so it was not applied.",
    "duplicate_wellspring_id": "The same Wellspring ID is used by more than one record, so it was not applied.",
    "no_matching_matter": "No matter here has that tracking code.",
    "wellspring_conflict": "This matter already has a different Wellspring ID; it was not overwritten.",
    "cooldown": "A manual refresh was run very recently.",
    "budget_exhausted": "The daily Salesforce call budget is used up.",
    "already_running": "Another sync is already running.",
    "not_configured": "No read-only Salesforce credential is configured.",
    "invalid_trigger": "Unknown sync trigger.",
    "unauthorized": "Salesforce rejected the read-only credential.",
    "http_error": "Salesforce returned an error.",
    "unreachable": "Salesforce could not be reached.",
    "bad_reply": "Salesforce sent a reply in an unexpected format.",
    "too_many_pages": "Salesforce returned more pages than the safety limit allows.",
    "db_error": "The platform could not save the results, so nothing was changed.",
}


def reason_text(code) -> str:
    if not code:
        return ""
    return REASON_TEXT.get(code, "Unknown reason")


def sync_status(conn, settings, now: datetime = None) -> dict:
    """Read-only summary for the /sync page (works with the app role)."""
    now = now or datetime.utcnow()
    with conn.cursor() as cur:
        cur.execute("SELECT trigger_type, status, reason, started_at, calls_made, matters_updated, contacts_cached, "
                    "flags_raised FROM sync_run ORDER BY started_at DESC, run_id DESC LIMIT 1")
        row = cur.fetchone()
        last_run = None if row is None else {
            "trigger_type": row[0], "status": row[1], "reason": row[2], "started_at": str(row[3])[:19],
            "calls_made": row[4], "matters_updated": row[5], "contacts_cached": row[6], "flags_raised": row[7]}
        cur.execute("SELECT COALESCE(SUM(calls_made), 0) FROM sync_run WHERE status <> 'refused' "
                    "AND started_at >= %s AND started_at < %s", (_midnight(now), _midnight(now) + timedelta(days=1)))
        calls_today = int(cur.fetchone()[0])
        cur.execute("SELECT COUNT(*) FROM crm_contact")
        contacts = int(cur.fetchone()[0])
        cur.execute("SELECT sf_id, object_type, reason, first_seen_at FROM sync_flag WHERE resolved_at IS NULL "
                    "ORDER BY first_seen_at DESC, flag_id DESC LIMIT 100")
        flags = [{"sf_id": r[0], "object_type": r[1], "reason": r[2], "first_seen_at": str(r[3])[:19]}
                 for r in cur.fetchall()]
    return {"enabled": settings.sync_enabled, "budget": settings.sync_daily_call_budget, "calls_today": calls_today,
            "contacts_cached": contacts, "last_run": last_run, "flags": flags}


def refresh(settings, trigger: str, *, actor_user_id: str = None, client=None, now: datetime = None) -> SyncResult:
    """Open the sync-role connection and run one pass. Refuses before any I/O when no credential is configured."""
    if not settings.sync_enabled:
        return SyncResult("refused", "not_configured")
    from otd.db import connect  # lazy: pure-domain tests need no driver
    client = client or SfdcClient(settings.sfdc_mock_url, settings.sfdc_api_token)
    conn = connect(settings, "sync")
    try:
        return run_sync(conn, client, settings, trigger, now=now, actor_user_id=actor_user_id)
    finally:
        conn.close()


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def cli(argv=None, *, settings=None, refresh_fn=refresh, out=print) -> int:
    """`python -m otd.sync run` performs one scheduled pass (put it in an hourly cron job)."""
    parser = argparse.ArgumentParser(prog="otd.sync", description="Read-only Salesforce sync")
    parser.add_argument("command", choices=["run"])
    parser.parse_args(argv)
    if settings is None:
        from otd.config import Settings
        settings = Settings.from_env(os.environ)
    result = refresh_fn(settings, "scheduled")
    if result.status == "ok":
        out(f"Sync ok: {_plural(result.matters_updated, 'matter')} updated, "
            f"{_plural(result.contacts_cached, 'contact')} cached, {_plural(result.flags, 'flag')} open, "
            f"{result.calls} calls")
        return 0
    out(f"Sync {result.status}: {reason_text(result.reason)}")
    return 1


if __name__ == "__main__":
    raise SystemExit(cli())
