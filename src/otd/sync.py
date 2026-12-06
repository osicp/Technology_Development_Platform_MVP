"""One-way, read-only Salesforce synchronization (FR-Extraction-03). Standard library only in this part.

The client can only issue GET. Records are screened for Level 1 data before they go anywhere: a record that
contains it is discarded and flagged by its Salesforce ID (never by content). Manual refreshes obey a cooldown and
every run obeys the daily call budget. Error codes are short words that never carry URLs, tokens or record text.
"""
from __future__ import annotations

import json
import math
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime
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
