from __future__ import annotations

import asyncio
import json
from typing import Any


class OpsEventBus:
    """In-process pub/sub bus for SSE live updates to the ops console."""

    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[str]] = set()

    def subscribe(self) -> asyncio.Queue[str]:
        q: asyncio.Queue[str] = asyncio.Queue(maxsize=64)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[str]) -> None:
        self._subscribers.discard(q)

    def publish(self, event_type: str, payload: dict[str, Any] | None = None) -> None:
        msg = json.dumps({"type": event_type, "payload": payload or {}}, ensure_ascii=False)
        for q in list(self._subscribers):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:
                pass
