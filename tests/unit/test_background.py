# ABOUTME: Unit tests for the thread that runs device work: results, cancellation at close, and work after close.
# ABOUTME: Cancelled work must get the chance to release the device.
import asyncio
import gc
import threading
from concurrent.futures import CancelledError

import pytest

from idevice_configurator.gui.background import Background


async def answer() -> int:
    return 42


def test_work_returns_its_result() -> None:
    background = Background()
    assert background.submit(answer()).result(timeout=5) == 42
    background.close()


def test_close_cancels_the_running_work_and_lets_it_clean_up() -> None:
    background = Background()
    started, released = threading.Event(), threading.Event()

    async def hold_the_device() -> None:
        try:
            started.set()
            await asyncio.sleep(60)
        finally:
            released.set()

    future = background.submit(hold_the_device())
    assert started.wait(timeout=5)
    background.close()
    assert released.is_set()
    assert future.cancelled()


def test_cancel_ends_the_work_after_its_cleanup_and_accepts_new_work() -> None:
    background = Background()
    started, released = threading.Event(), threading.Event()

    async def hold_the_device() -> None:
        try:
            started.set()
            await asyncio.sleep(60)
        finally:
            await asyncio.sleep(0.05)
            released.set()

    future = background.submit(hold_the_device())
    assert started.wait(timeout=5)
    background.cancel(future)
    with pytest.raises(CancelledError):
        future.result(timeout=5)
    assert released.is_set()
    assert background.submit(answer()).result(timeout=5) == 42
    background.close()


@pytest.mark.parametrize("end", ["cancel", "close"])
def test_cleanup_can_still_use_the_helper_tasks_of_the_work(end: str) -> None:
    """pymobiledevice3 reads replies in a helper task, and needs a reply to release the device."""
    background = Background()
    started, released = threading.Event(), threading.Event()

    async def hold_the_device() -> None:
        requests: asyncio.Queue[asyncio.Future[None]] = asyncio.Queue()

        async def reply() -> None:
            while True:
                (await requests.get()).set_result(None)

        helper = asyncio.create_task(reply())
        await asyncio.sleep(0)
        try:
            started.set()
            await asyncio.sleep(60)
        finally:
            answered = asyncio.get_running_loop().create_future()
            requests.put_nowait(answered)
            await asyncio.wait_for(answered, timeout=2)
            released.set()
            helper.cancel()

    future = background.submit(hold_the_device())
    assert started.wait(timeout=5)
    background.cancel(future) if end == "cancel" else background.close()
    assert released.wait(timeout=5)
    if end == "cancel":
        background.close()


def test_work_after_close_is_cancelled() -> None:
    background = Background()
    background.close()
    assert background.submit(answer()).cancelled()


def test_running_work_survives_garbage_collection_when_the_caller_keeps_no_reference() -> None:
    background = Background()
    started = threading.Event()
    collected = threading.Event()

    async def work() -> None:
        never = asyncio.get_running_loop().create_future()
        started.set()
        try:
            await never
        except GeneratorExit:
            collected.set()
            raise

    background.submit(work())
    assert started.wait(timeout=5)
    gc.collect()
    assert not collected.is_set()
    background.close()
