"""Mock Salesforce: a stand-in for the external CRM (FR-Extraction-03). Standard library only.

It is NOT part of the platform. It answers GET only with a bearer token, refuses every write method with 405,
and re-reads its JSON data file on each request, so a demo can simulate Dana entering a Wellspring ID in the real
systems without the platform ever writing to Salesforce.

    python -m otd.sfdc_mock serve --port 8081          # token from SFDC_MOCK_TOKEN (default: mock-token)
    python -m otd.sfdc_mock set-wellspring 2026-ENGR-0001 WS-2026-0001
"""
from __future__ import annotations

import argparse
import copy
import hmac
import json
import os
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

DEFAULT_PATH = "sfdc_mock_data.json"
PAGE_SIZE = 200
DEFAULT_DATA = {
    "contacts": [
        {"salesforce_id": "003SYN0001", "name": "Alex Rivera", "email": "alex.rivera@synthetic-utilities.invalid",
         "account_name": "Synthetic Utilities Co."},
        {"salesforce_id": "003SYN0002", "name": "Jordan Lee", "email": "jordan.lee@synthetic-labs.invalid",
         "account_name": "Synthetic Labs Inc."},
        {"salesforce_id": "003SYN0003", "name": "Sam Patel", "email": "sam.patel@synthetic-schools.invalid",
         "account_name": "Synthetic School District"},
        # Synthetic Level 1 demo record: the platform must discard it and flag this Salesforce ID.
        {"salesforce_id": "003SYN0004", "name": "Casey Morgan", "email": "casey.morgan@synthetic-labs.invalid",
         "account_name": "Notes: SSN 123-45-6789 on file"},
    ],
    "disclosures": [
        {"salesforce_id": "a01SYN0001", "tracking_code": "2099-ENGR-0042", "wellspring_id": "WS-2099-0042"},
    ],
}
_TRACKING_RE = re.compile(r"[0-9]{4}-[A-Z]{3,5}-[0-9]{4}")
_WELLSPRING_RE = re.compile(r"[A-Z0-9][A-Z0-9-]{3,38}[A-Z0-9]")


def load_data(path):
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return copy.deepcopy(DEFAULT_DATA)


def set_wellspring(path: str, tracking_code: str, wellspring_id: str) -> None:
    """Simulate Dana entering a Wellspring ID in the real systems (edits only the mock's own data file)."""
    if not _TRACKING_RE.fullmatch(tracking_code or ""):
        raise ValueError("The tracking code must look like 2026-ENGR-0001: year, college code, then a "
                         "4-digit number (for example 0004, not 004).")
    if not _WELLSPRING_RE.fullmatch(wellspring_id or ""):
        raise ValueError("The Wellspring ID must be 5 to 40 capital letters, digits or hyphens, "
                         "for example WS-2026-0001.")
    data = load_data(path)
    rows = data.setdefault("disclosures", [])
    for row in rows:
        if row.get("tracking_code") == tracking_code:
            row["wellspring_id"] = wellspring_id
            break
    else:
        rows.append({"salesforce_id": f"a01SYN{len(rows) + 1:04d}", "tracking_code": tracking_code,
                     "wellspring_id": wellspring_id})
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)


class _Handler(BaseHTTPRequestHandler):
    server_version = "MockSalesforce/0.1"

    def log_message(self, *args):  # keep the demo console quiet; never log headers (token)
        pass

    def _send(self, status, body=None, headers=None):
        payload = b"" if body is None else json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(payload)

    def _refuse_write(self):
        self.server.methods.append(self.command)
        self._send(405, {"error": "read-only"}, {"Allow": "GET"})

    do_POST = do_PUT = do_PATCH = do_DELETE = _refuse_write

    def do_GET(self):
        srv = self.server
        srv.methods.append("GET")
        supplied = self.headers.get("Authorization", "")
        if not hmac.compare_digest(supplied.encode(), f"Bearer {srv.token}".encode()):
            return self._send(401, {"error": "unauthorized"})
        url = urlparse(self.path)
        kind = {"/api/v1/contacts": "contacts", "/api/v1/disclosures": "disclosures"}.get(url.path)
        if kind is None:
            return self._send(404, {"error": "not found"})
        srv.call_count += 1
        try:
            page = max(1, int(parse_qs(url.query).get("page", ["1"])[0]))
        except ValueError:
            page = 1
        records = load_data(srv.data_path).get(kind, [])
        start = (page - 1) * srv.page_size
        chunk = records[start:start + srv.page_size]
        more = start + srv.page_size < len(records)
        self._send(200, {"records": chunk, "next": f"{url.path}?page={page + 1}" if more else None})


def make_server(port: int, token: str, data_path: str = None, host: str = "127.0.0.1") -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer((host, port), _Handler)
    srv.token, srv.data_path, srv.page_size = token, data_path, PAGE_SIZE
    srv.call_count, srv.methods = 0, []
    return srv


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="otd.sfdc_mock", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    serve = sub.add_parser("serve")
    serve.add_argument("--port", type=int, default=8081)
    serve.add_argument("--data", default=os.environ.get("SFDC_MOCK_DATA", DEFAULT_PATH))
    setter = sub.add_parser("set-wellspring")
    setter.add_argument("tracking_code")
    setter.add_argument("wellspring_id")
    setter.add_argument("--data", default=os.environ.get("SFDC_MOCK_DATA", DEFAULT_PATH))
    args = parser.parse_args(argv)
    if args.cmd == "set-wellspring":
        try:
            set_wellspring(args.data, args.tracking_code, args.wellspring_id)
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        print(f"Mock Salesforce now lists {args.wellspring_id} for {args.tracking_code}")
        return 0
    token = os.environ.get("SFDC_MOCK_TOKEN", "mock-token")
    srv = make_server(args.port, token, args.data)
    print(f"Mock Salesforce (GET only) on http://127.0.0.1:{args.port}, data file: {args.data}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
