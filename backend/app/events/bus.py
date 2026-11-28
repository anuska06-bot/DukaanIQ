import asyncio
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, AsyncGenerator, Dict, List
import json

from app.core.security import utcnow


@dataclass
class DomainEvent:
    shop_id: str
    event_type: str
    payload: Dict[str, Any]
    timestamp: str


class EventBus:
    """In-process async pub/sub event bus scoped by shop_id for SSE streams."""

    def __init__(self) -> None:
        self._subscribers: Dict[str, List[asyncio.Queue[DomainEvent]]] = defaultdict(list)

    def publish(self, shop_id: str, event_type: str, payload: Dict[str, Any] | None = None) -> None:
        event = DomainEvent(
            shop_id=shop_id,
            event_type=event_type,
            payload=payload or {},
            timestamp=utcnow().isoformat(),
        )
        queues = list(self._subscribers.get(shop_id, []))
        for q in queues:
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                pass

    async def subscribe(self, shop_id: str) -> AsyncGenerator[str, None]:
        queue: asyncio.Queue[DomainEvent] = asyncio.Queue(maxsize=100)
        self._subscribers[shop_id].append(queue)
        try:
            # Initial keepalive event
            yield f"event: connected\ndata: {json.dumps({'ok': True})}\n\n"
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=20.0)
                    data = json.dumps({
                        "type": event.event_type,
                        "payload": event.payload,
                        "timestamp": event.timestamp,
                    })
                    yield f"event: {event.event_type}\ndata: {data}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            if queue in self._subscribers.get(shop_id, []):
                self._subscribers[shop_id].remove(queue)


event_bus = EventBus()
