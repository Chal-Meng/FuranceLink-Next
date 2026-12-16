from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID, uuid4

import pytest
import yaml
from jsonschema import Draft202012Validator, FormatChecker

from interface_kit.app import create_app
from interface_kit.store import SQLiteJobStore
from tools.generate_types import ROOT, generate

API = "/api/v1/jobs"
SPEC = yaml.safe_load((ROOT / "contracts/openapi.yaml").read_text(encoding="utf-8"))
JOB = SPEC["paths"][API]["post"]["requestBody"]["content"]["application/json"]["example"]


@pytest.fixture
def client():
    store = SQLiteJobStore()
    try:
        yield create_app(store).test_client()
    finally:
        store.close()


def validate(schema, value):
    root = {"components": SPEC["components"], **schema}
    Draft202012Validator(root, format_checker=FormatChecker()).validate(value)


def check(response, method, status, path=API):
    assert response.status_code == status
    assert response.mimetype == "application/json"
    assert response.headers["Cache-Control"] == "no-store"
    trace = response.headers["X-Trace-Id"]
    UUID(trace)
    entry = SPEC["paths"][path][method]["responses"][str(status)]
    if "$ref" in entry:
        entry = SPEC["components"]["responses"][entry["$ref"].rsplit("/", 1)[1]]
    validate(entry["content"]["application/json"]["schema"], response.json)
    if status >= 400:
        assert response.json["error"]["traceId"] == trace
    return response.json


def post(client, key="example", job=JOB):
    return client.post(API, headers={"Idempotency-Key": key}, json=job)


def test_contract_and_types_are_current():
    for schema in SPEC["components"]["schemas"].values():
        Draft202012Validator.check_schema(schema)
    validate({"$ref": "#/components/schemas/JobRequest"}, JOB)
    assert generate() == (ROOT / "frontend/src/types/contracts.ts").read_text(encoding="utf-8")


def test_accept_replay_conflict_and_lookup(client):
    first = post(client)
    receipt = check(first, "post", 201)
    assert first.headers["Idempotency-Replayed"] == "false"
    assert set(receipt) == {"name", "state", "jobId"}
    again = client.post(
        API,
        data='{"parameters":{"message":"hello"}, "name":"demo.echo"}',
        headers={"Idempotency-Key": "example"},
        content_type="application/json",
    )
    assert check(again, "post", 200) == receipt
    assert again.headers["Idempotency-Replayed"] == "true"
    assert again.headers["X-Trace-Id"] != first.headers["X-Trace-Id"]
    conflict = check(post(client, job={"name": "demo.other"}), "post", 409)
    assert conflict["error"]["code"] == "KEY_CONFLICT"
    path = API + "/{jobId}"
    assert check(client.get(API + "/" + receipt["jobId"]), "get", 200, path) == receipt
    check(client.get(API + "/" + str(uuid4())), "get", 404, path)


@pytest.mark.parametrize("bad", ["", "bad key", "x" * 129])
def test_invalid_key(client, bad):
    assert check(post(client, key=bad), "post", 400)["error"]["code"] == "INVALID_KEY"


@pytest.mark.parametrize(
    "data",
    [
        b'{"name":"one","name":"two"}',
        b'{"name":NaN}',
        b'"\xff"',
        b"{} trailing",
        b'"\x00"',
        b'{"name":"demo","parameters":{"x":1e-999}}',
        b'{"name":"demo","parameters":{"x":"\\ud800"}}',
    ],
)
def test_invalid_json(client, data):
    res = client.post(API, data=data, headers={"Idempotency-Key": "a"}, content_type="application/json")
    assert check(res, "post", 400)["error"]["code"] == "INVALID_JSON"


@pytest.mark.parametrize(
    "job",
    [
        [],
        {},
        {"name": 1},
        {"name": "bad!"},
        {"name": "a" * 65},
        {"name": "a", "extra": 1},
        {"name": "demo", "parameters": []},
    ],
)
def test_invalid_shape(client, job):
    check(post(client, job=job), "post", 422)


def test_body_size_and_content_type(client):
    check(client.post(API, data=b"{}"), "post", 415)
    client.application.config["MAX_CONTENT_LENGTH"] = 8
    check(post(client), "post", 413)


def test_keyset_pagination(client):
    assert check(client.get(API), "get", 200) == {"items": [], "hasMore": False, "nextCursor": None}
    receipts = [post(client, key=str(i)).json for i in range(3)]
    page = check(client.get(API, query_string={"limit": 2}), "get", 200)
    assert page["items"] == receipts[:2] and page["hasMore"]
    token = page["nextCursor"]
    last = check(client.get(API, query_string={"cursor": token}), "get", 200)
    assert last == {"items": receipts[2:], "hasMore": False, "nextCursor": None}
    bad = ("A" if token[0] != "A" else "B") + token[1:]
    invalid = check(client.get(API, query_string={"cursor": bad}), "get", 400)
    assert invalid["error"]["code"] == "INVALID_CURSOR"


@pytest.mark.parametrize(
    "query",
    [
        "limit=0",
        "limit=-1",
        "limit=101",
        "limit=1&limit=2",
        "cursor=",
        "cursor=x",
        "sort=name",
    ],
)
def test_invalid_page(client, query):
    check(client.get(API + "?" + query), "get", 400)


def test_concurrent_calls_and_restart(tmp_path):
    path = tmp_path / "jobs.db"
    stores = [SQLiteJobStore(path), SQLiteJobStore(path)]
    ready = Barrier(2)

    def accept(store):
        ready.wait(timeout=10)
        return store.accept("key", "digest", "demo.echo")

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            a, b = pool.map(accept, stores)
        assert a[0] == b[0] and a[1] != b[1]
    finally:
        for store in stores:
            store.close()

    reopened = SQLiteJobStore(path)
    try:
        assert reopened.accept("key", "digest", "demo.echo") == (a[0], True)
        assert reopened.page(0, 10) == [a[0]]
    finally:
        reopened.close()


def test_unhandled_errors_do_not_leak_details(client, monkeypatch):
    def broken(*args):
        raise RuntimeError("internal context")

    monkeypatch.setattr(client.application.extensions["jobs"], "accept", broken)
    error = check(post(client), "post", 500)
    assert error["error"]["retryable"]
    assert "internal context" not in str(error)
