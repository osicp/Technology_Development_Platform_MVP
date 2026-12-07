"""Slice 11a: mock Salesforce (FR-Extraction-03 stand-in). External system: GET-only, token-guarded, file-backed."""
import json
import threading
import urllib.error
import urllib.request

import pytest

from otd.sfdc_mock import DEFAULT_DATA, make_server, set_wellspring

TOKEN = "mock-token"


@pytest.fixture
def server(tmp_path):
    srv = make_server(0, TOKEN, data_path=str(tmp_path / "sfdc.json"))
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv
    srv.shutdown()
    srv.server_close()


def call(server, method, path, token=TOKEN):
    req = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}{path}", method=method,
                                 data=b"{}" if method in ("POST", "PUT", "PATCH") else None)
    if token is not None:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, dict(resp.headers), json.loads(resp.read() or b"null")
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), None


def test_default_data_has_clean_contacts_a_level1_contact_and_a_disclosure():
    assert len(DEFAULT_DATA["contacts"]) >= 3 and DEFAULT_DATA["disclosures"]
    assert any("123-45-6789" in json.dumps(c) for c in DEFAULT_DATA["contacts"])  # synthetic Level 1 demo record


def test_authorized_get_returns_contacts_and_disclosures(server):
    status, _, body = call(server, "GET", "/api/v1/contacts")
    assert status == 200 and body["records"] and body["next"] is None
    status, _, body = call(server, "GET", "/api/v1/disclosures")
    assert status == 200 and all({"salesforce_id", "tracking_code", "wellspring_id"} <= set(r) for r in body["records"])


def test_missing_or_wrong_token_is_401_and_returns_no_records(server):
    for token in (None, "wrong", ""):
        status, _, body = call(server, "GET", "/api/v1/contacts", token=token)
        assert status == 401 and body is None


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_every_write_method_is_refused_and_changes_nothing(server, method):
    before = call(server, "GET", "/api/v1/disclosures")[2]
    status, headers, _ = call(server, method, "/api/v1/disclosures")
    assert status == 405 and headers.get("Allow") == "GET"
    assert call(server, "GET", "/api/v1/disclosures")[2] == before


def test_unknown_path_is_404(server):
    assert call(server, "GET", "/api/v1/nothing")[0] == 404


def test_pagination_follows_next_links(server):
    server.page_size = 1
    status, _, body = call(server, "GET", "/api/v1/contacts")
    assert len(body["records"]) == 1 and body["next"] == "/api/v1/contacts?page=2"
    seen, path = [], "/api/v1/contacts"
    while path:
        _, _, body = call(server, "GET", path)
        seen += [r["salesforce_id"] for r in body["records"]]
        path = body["next"]
    assert seen == [c["salesforce_id"] for c in DEFAULT_DATA["contacts"]]


def test_data_file_is_reread_on_every_request(server, tmp_path):
    set_wellspring(str(tmp_path / "sfdc.json"), "2026-ENGR-0001", "WS-2026-0001")
    records = call(server, "GET", "/api/v1/disclosures")[2]["records"]
    assert {"tracking_code": "2026-ENGR-0001", "wellspring_id": "WS-2026-0001"}.items() <= records[-1].items()


def test_set_wellspring_updates_an_existing_record_and_validates_input(tmp_path):
    path = str(tmp_path / "sfdc.json")
    set_wellspring(path, "2026-ENGR-0002", "WS-2026-0002")
    set_wellspring(path, "2026-ENGR-0002", "WS-2026-0003")
    rows = [r for r in json.load(open(path))["disclosures"] if r["tracking_code"] == "2026-ENGR-0002"]
    assert len(rows) == 1 and rows[0]["wellspring_id"] == "WS-2026-0003"
    for bad in (("not-a-code", "WS-2026-0004"), ("2026-ENGR-0003", "bad id!")):
        with pytest.raises(ValueError):
            set_wellspring(path, *bad)


def test_server_counts_authorized_get_calls_and_records_methods(server):
    call(server, "GET", "/api/v1/contacts")
    call(server, "GET", "/api/v1/contacts", token="bad")
    call(server, "POST", "/api/v1/contacts")
    assert server.call_count == 1 and "POST" in server.methods and server.methods.count("GET") == 2


# ---- command line: friendly errors instead of tracebacks --------------------------------------
def test_cli_set_wellspring_succeeds_and_confirms(tmp_path, capsys):
    from otd.sfdc_mock import main
    path = tmp_path / "sfdc.json"
    assert main(["set-wellspring", "2026-ENGR-0004", "WS-2026-0001", "--data", str(path)]) == 0
    assert "WS-2026-0001" in capsys.readouterr().out and path.exists()


def test_cli_explains_a_bad_tracking_code_in_plain_words(tmp_path, capsys):
    from otd.sfdc_mock import main
    path = tmp_path / "sfdc.json"
    assert main(["set-wellspring", "2026-ENGR-004", "WS-2026-0001", "--data", str(path)]) == 2
    err = capsys.readouterr().err
    assert "Traceback" not in err and "tracking code" in err.lower() and "2026-ENGR-0001" in err
    assert not path.exists()


def test_cli_explains_a_bad_wellspring_id_in_plain_words(tmp_path, capsys):
    from otd.sfdc_mock import main
    path = tmp_path / "sfdc.json"
    assert main(["set-wellspring", "2026-ENGR-0004", "bad id!", "--data", str(path)]) == 2
    err = capsys.readouterr().err
    assert "wellspring id" in err.lower() and "WS-2026-0001" in err and not path.exists()
