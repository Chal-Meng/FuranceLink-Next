"""Bounded background task lifecycle with deterministic shutdown."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable


class TaskRegistry:
    def __init__(self) -> None:
        self._tasks: set[asyncio.Task[None]] = set()
        self._closing = False

    def spawn(self, factory: Callable[[], Awaitable[None]], *, name: str) -> asyncio.Task[None]:
        if self._closing:
            raise RuntimeError("runtime is closing")

        async def run() -> None:
            await factory()

        task: asyncio.Task[None] = asyncio.create_task(run(), name=name)
        self._tasks.add(task)
        task.add_done_callback(self._finished)
        return task

    def _finished(self, task: asyncio.Task[None]) -> None:
        self._tasks.discard(task)
        if task.cancelled():
            return
        error = task.exception()
        if error is not None:
            # Surface failures to the composition root; never fire-and-forget.
            asyncio.get_running_loop().call_exception_handler(
                {"message": "unhandled runtime task failure", "exception": error, "task": task}
            )

    async def close(self, timeout: float = 5.0) -> None:
        self._closing = True
        tasks = tuple(self._tasks)
        for task in tasks:
            task.cancel()
        if tasks:
            done, pending = await asyncio.wait(tasks, timeout=timeout)
            if pending:
                for task in pending:
                    task.cancel()
                # A task swallowing cancellation cannot be force-stopped by
                # asyncio. Surface a bounded failure instead of awaiting forever.
                raise TimeoutError("runtime tasks did not stop")
            await asyncio.gather(*done, return_exceptions=True)
