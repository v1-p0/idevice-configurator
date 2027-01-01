# ABOUTME: Runs the asynchronous device code on its own thread, so the window never freezes.
# ABOUTME: It knows nothing about Qt.
import asyncio
import threading
from collections.abc import Coroutine
from concurrent.futures import Future
from typing import Any


class Background:
    def __init__(self) -> None:
        self._closed = False
        # The event loop references its tasks only weakly. Without this set, garbage collection can end running work.
        # It has only the submitted work, not the helper tasks of that work: its cleanup can still need those.
        self._tasks: dict[Future[Any], asyncio.Task[Any]] = {}
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, name="device", daemon=True)
        self._thread.start()

    def submit[T](self, work: Coroutine[Any, Any, T]) -> Future[T]:
        if self._closed:
            work.close()
            cancelled: Future[T] = Future()
            cancelled.cancel()
            return cancelled
        future: Future[T] = Future()

        def finish(task: asyncio.Task[T]) -> None:
            del self._tasks[future]
            if task.cancelled():
                future.cancel()
            elif error := task.exception():
                future.set_exception(error)
            else:
                future.set_result(task.result())

        def start() -> None:
            task = self._loop.create_task(work)
            self._tasks[future] = task
            task.add_done_callback(finish)

        self._loop.call_soon_threadsafe(start)
        return future

    def cancel(self, future: Future[Any]) -> None:
        """Cancel the work of `future`. The future ends only after the work has released the device."""

        def cancel_task() -> None:
            if task := self._tasks.get(future):
                task.cancel()

        self._loop.call_soon_threadsafe(cancel_task)

    def close(self) -> None:
        """Cancel the running work, let it release the device, then stop the thread."""

        async def cancel_all() -> None:
            tasks = set(self._tasks.values()) - {asyncio.current_task()}
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

        self.submit(cancel_all()).result()
        self._closed = True
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join()
        self._loop.close()
