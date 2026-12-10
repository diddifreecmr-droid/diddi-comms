"""Ticket 453: the delivery acknowledgement crashed with AttributeError (500) because
`MessageRepository` had no `find_by_id`. These tests run the real service, not a mock of it."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app_base.modules.conversations.application import MessageDeliveryService
from app_base.modules.conversations.infra.repositories import MessageRepository

pytestmark = pytest.mark.unit


def _session(message: object | None, delivery: object | None) -> MagicMock:
    session = MagicMock()
    session.get = AsyncMock(return_value=message)
    result = MagicMock()
    result.scalar_one_or_none.return_value = delivery
    session.execute = AsyncMock(return_value=result)
    return session


@pytest.mark.asyncio
async def test_message_repository_finds_a_message_by_id() -> None:
    message = object()
    session = _session(message, None)
    assert await MessageRepository(session).find_by_id(uuid4()) is message


@pytest.mark.asyncio
async def test_recipient_acknowledges_delivery_then_read() -> None:
    conversation_id, message_id, recipient = uuid4(), uuid4(), uuid4()
    message = SimpleNamespace(id=message_id, conversation_id=conversation_id, sequence=3)
    delivery = SimpleNamespace(status="accepted", delivered_at=None, read_at=None)
    session = _session(message, delivery)
    service = MessageDeliveryService(session)

    delivered = await service.acknowledge(
        conversation_id=conversation_id, message_id=message_id, recipient_user_id=recipient, status="delivered"
    )
    assert (delivered.changed, delivered.status) == (True, "delivered")

    read = await service.acknowledge(
        conversation_id=conversation_id, message_id=message_id, recipient_user_id=recipient, status="read"
    )
    assert (read.changed, read.status) == (True, "read")

    again = await service.acknowledge(
        conversation_id=conversation_id, message_id=message_id, recipient_user_id=recipient, status="delivered"
    )
    assert again.changed is False
    # an outbox event and an audit row were added for each real change
    assert session.add.call_count >= 4


@pytest.mark.asyncio
async def test_sender_is_not_a_recipient_and_gets_a_clean_denial_not_a_crash() -> None:
    conversation_id, message_id = uuid4(), uuid4()
    message = SimpleNamespace(id=message_id, conversation_id=conversation_id, sequence=1)
    service = MessageDeliveryService(_session(message, None))
    with pytest.raises(PermissionError, match="ACTOR_NOT_MESSAGE_RECIPIENT"):
        await service.acknowledge(
            conversation_id=conversation_id, message_id=message_id, recipient_user_id=uuid4(), status="delivered"
        )


@pytest.mark.asyncio
async def test_unknown_message_is_a_lookup_error() -> None:
    service = MessageDeliveryService(_session(None, None))
    with pytest.raises(LookupError, match="MESSAGE_NOT_FOUND"):
        await service.acknowledge(
            conversation_id=uuid4(), message_id=uuid4(), recipient_user_id=uuid4(), status="delivered"
        )
