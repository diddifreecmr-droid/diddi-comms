from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest

from app_base.core.observability.context import get_request_id
from app_base.modules.events.consumer import InboundEvent, RedisStreamConsumer

EVENT_ID = UUID("cccccccc-3333-3333-3333-cccccccccccc")
TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736"
TRACEPARENT = f"00-{TRACE_ID}-00f067aa0ba902b7-01"


def _fields(**extra: object) -> dict[str, str]:
    envelope = {"event_id": str(EVENT_ID), "event_type": "support.case.updated.v1", "aggregate_id": "x", "payload": {}}
    envelope.update(extra)
    return {"event": json.dumps(envelope)}


def test_envelope_without_correlation_fields_still_parses() -> None:
    event = InboundEvent.from_stream_fields(_fields())
    assert (event.request_id, event.traceparent, event.tracestate) == (None, None, None)


def test_envelope_carries_request_id_and_traceparent() -> None:
    event = InboundEvent.from_stream_fields(_fields(request_id="req-9", traceparent=TRACEPARENT, tracestate="a=b"))
    assert (event.request_id, event.traceparent, event.tracestate) == ("req-9", TRACEPARENT, "a=b")


def test_non_string_correlation_fields_are_ignored_not_fatal() -> None:
    event = InboundEvent.from_stream_fields(_fields(request_id=123, traceparent={"a": 1}))
    assert event.request_id is None and event.traceparent is None


@pytest.mark.asyncio
async def test_consumer_binds_ids_while_projecting_and_restores_after() -> None:
    seen: dict[str, object] = {}

    async def handle(session: object, event: InboundEvent) -> None:
        seen["request_id"] = get_request_id()

    session = AsyncMock()
    session.get.return_value = None
    session.add = MagicMock()
    factory = MagicMock()
    factory.return_value.__aenter__.return_value = session
    consumer = RedisStreamConsumer(
        factory,
        AsyncMock(),
        metrics_redis=AsyncMock(),
        consumer_name="test",
        handler=MagicMock(handle=handle),
    )

    ok = await consumer._process_entry("1-0", _fields(request_id="req-9", traceparent=TRACEPARENT))

    assert ok is True
    assert seen["request_id"] == "req-9"
    assert get_request_id() is None


def test_carrier_holds_only_the_ids_that_were_sent() -> None:
    assert InboundEvent.from_stream_fields(_fields()).carrier() == {}
    carrier = InboundEvent.from_stream_fields(_fields(request_id="req-9", traceparent=TRACEPARENT)).carrier()
    assert carrier == {"request_id": "req-9", "traceparent": TRACEPARENT}
