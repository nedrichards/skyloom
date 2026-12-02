"""A bounded async worker; completion always dispatched on GTK's main thread."""

import asyncio
import concurrent.futures
import threading
from contextvars import Context

from gi.repository import GLib

from .errors import message

MEDIA_DEFERRED = object()
MAX_PENDING = 32
# Keep one of the four image execution slots available for an explicit request.
MAX_AUTOMATIC_MEDIA = 3


class Worker:
    def __init__(self):
        self.loop = asyncio.EventLoop()
        self.closed = False
        self.cleanup = None
        self.after_dispatch = lambda: None
        self.media_available = lambda: None
        self.pending = set()
        self._pending_lock = threading.Lock()
        self._media_pending = 0
        self._media_waiting = False
        self.thread = threading.Thread(
            target=self._run, name="skyloom-network", daemon=True, context=Context()
        )
        self.thread.start()

    def _run(self):
        try:
            self.loop.run_forever()
            self.loop.run_until_complete(self._shutdown())
        finally:
            self.loop.close()

    async def _shutdown(self):
        # Even an empty gather must execute inside the running loop on Python 3.14.
        pending = asyncio.all_tasks() - {asyncio.current_task()}
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        try:
            if self.cleanup is not None:
                await self.cleanup
        finally:
            await self.loop.shutdown_asyncgens()
            await self.loop.shutdown_default_executor()

    def submit(self, coro, done=lambda _x: None, error=lambda _x: None, *, automatic_media=False):
        with self._pending_lock:
            full = len(self.pending) >= MAX_PENDING
            defer_media = automatic_media and (full or self._media_pending >= MAX_AUTOMATIC_MEDIA)
            if defer_media:
                self._media_waiting = True
            future = None
            if not self.closed and not full and not defer_media:
                future = asyncio.run_coroutine_threadsafe(coro, self.loop)
                self.pending.add(future)
                self._media_pending += automatic_media

        if future is None:
            coro.close()
            if defer_media and not self.closed:
                return MEDIA_DEFERRED
            if not self.closed:
                GLib.idle_add(
                    self.dispatch,
                    error,
                    "Skyloom is busy loading content. Wait a moment, then try again.",
                )
            return None

        def finished(f):
            with self._pending_lock:
                self.pending.discard(f)
                self._media_pending -= automatic_media
                resume_media = self._media_waiting and self._media_pending < MAX_AUTOMATIC_MEDIA
                if resume_media:
                    self._media_waiting = False
            if resume_media and not self.closed:
                GLib.idle_add(self.dispatch, lambda _value: self.media_available(), None)
            if self.closed or f.cancelled():
                return
            try:
                result = f.result()
                callback, value = done, result
            except asyncio.CancelledError, concurrent.futures.CancelledError:
                return
            except Exception as exc:  # noqa: BLE001 — sanitize every SDK failure before GTK dispatch.
                callback, value = error, message(exc)

            GLib.idle_add(self.dispatch, callback, value)

        future.add_done_callback(finished)
        return future

    def dispatch(self, callback, value):
        if not self.closed:
            try:
                callback(value)
            finally:
                self.after_dispatch()
        return False

    def close(self, cleanup=None):
        self.cleanup = cleanup
        with self._pending_lock:
            self.closed = True
            pending = tuple(self.pending)
        for future in pending:
            future.cancel()
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(timeout=3)
