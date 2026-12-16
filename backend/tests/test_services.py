import asyncio

import pytest

from interface_kit.app import create_app
from interface_kit.lifecycle import TaskRegistry
from interface_kit.store import SQLiteJobStore


def test_retry_audit_without_logging_headers_or_body():
    events = []

    class Writer:
        offline = True

        def write(self, event):
            if self.offline:
                raise OSError
            events.append(event)

    writer = Writer()
    store = SQLiteJobStore()
    try:
        app = create_app(store, audit_writer=writer)
        client = app.test_client()
        audit = app.extensions["audit"]

        def submit():
            return client.post(
                "/api/v1/jobs",
                headers={"Idempotency-Key": "opaque-key"},
                json={"name": "demo.echo", "parameters": {"message": "original-text"}},
            )

        first = submit()
        assert first.status_code == 201 and audit.degraded
        writer.offline = False
        assert submit().status_code == 200
        assert not audit.degraded and audit.failure_count == 1
        assert [e["event"] for e in events] == ["job_accepted", "job_replayed"]
        assert events[0]["details"] == {"jobId": first.json["jobId"]}
        assert "original-text" not in str(events) and "opaque-key" not in str(events)
    finally:
        store.close()


def test_close_cancels_running_tasks_and_rejects_new_work():
    async def run():
        registry = TaskRegistry()
        started = asyncio.Event()

        async def wait():
            started.set()
            await asyncio.Event().wait()

        task = registry.spawn(wait, name="example")
        await started.wait()
        await registry.close()
        assert task.cancelled()
        with pytest.raises(RuntimeError):
            registry.spawn(wait, name="late")

    asyncio.run(run())
