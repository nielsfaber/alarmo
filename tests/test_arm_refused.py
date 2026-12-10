"""Test that a refused arm command is reported back to the caller."""

import json
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from tests.helpers import (
    advance_time,
    cleanup_timers,
    assert_alarm_state,
    setup_alarmo_entry,
    patch_alarmo_integration_dependencies,
)
from tests.factories import AreaFactory, SensorFactory
from custom_components.alarmo import const
from custom_components.alarmo.mqtt import ATTR_MQTT, MqttHandler

ALARM_ENTITY = "alarm_control_panel.test_area_1"
SENSOR = "binary_sensor.generic_area_1_door_sensor"


@pytest.fixture(autouse=True)
def expected_lingering_timers():
    """Fix expected lingering timers for tests."""
    return True


async def _setup_arming_alarm(hass: Any, entry_id: str) -> None:
    """Set up an area that is in the middle of its exit delay."""
    area = AreaFactory.create_area(area_id="area_1")
    sensor_config = SensorFactory.create_door_sensor(entity_id=SENSOR)
    storage, entry = setup_alarmo_entry(
        hass, areas=[area], sensors=[sensor_config], entry_id=entry_id
    )
    with patch_alarmo_integration_dependencies(storage):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        hass.states.async_set(ALARM_ENTITY, "disarmed")
        hass.states.async_set(SENSOR, "off")
        await hass.async_block_till_done()
        await hass.services.async_call(
            "alarmo",
            "arm",
            {"entity_id": ALARM_ENTITY, "code": "1234"},
            blocking=True,
        )
        await advance_time(hass, 1)
        assert_alarm_state(hass, ALARM_ENTITY, "arming")


@pytest.mark.asyncio
async def test_arm_service_raises_when_alarm_is_arming(
    hass: Any, enable_custom_integrations: Any
):
    """The arm service call fails instead of succeeding while the alarm is arming."""
    await _setup_arming_alarm(hass, "test_arm_service_refused")
    events: list[tuple[Any, ...]] = []
    async_dispatcher_connect(hass, "alarmo_event", lambda *args: events.append(args))

    with pytest.raises(ServiceValidationError, match="from state arming"):
        await hass.services.async_call(
            "alarm_control_panel",
            "alarm_arm_away",
            {"entity_id": ALARM_ENTITY, "code": "1234"},
            blocking=True,
        )

    # the refusal is still announced and the alarm is left as it was
    await hass.async_block_till_done()
    assert any(args[0] == const.EVENT_COMMAND_NOT_ALLOWED for args in events)
    assert_alarm_state(hass, ALARM_ENTITY, "arming")
    await cleanup_timers(hass)


@pytest.mark.asyncio
async def test_alarmo_arm_service_raises_when_alarm_is_arming(
    hass: Any, enable_custom_integrations: Any
):
    """The alarmo.arm service call fails too when the alarm is not ready."""
    await _setup_arming_alarm(hass, "test_alarmo_arm_service_refused")

    with pytest.raises(ServiceValidationError, match="from state arming"):
        await hass.services.async_call(
            "alarmo",
            "arm",
            {"entity_id": ALARM_ENTITY, "code": "1234"},
            blocking=True,
        )

    assert_alarm_state(hass, ALARM_ENTITY, "arming")
    await cleanup_timers(hass)


@pytest.mark.asyncio
async def test_mqtt_arm_command_does_not_raise_when_refused():
    """A refused MQTT arm command is logged, it doesn't break the handler."""
    entity = MagicMock()
    entity.async_alarm_arm_away = AsyncMock(
        side_effect=ServiceValidationError("Cannot go to state armed_away.")
    )
    handler = object.__new__(MqttHandler)
    handler._subscribed_topics = []
    handler._subscriptions = []
    handler.hass = SimpleNamespace(data={const.DOMAIN: {"areas": {"area_1": entity}}})
    handler._config = {
        ATTR_MQTT: {
            const.ATTR_COMMAND_PAYLOAD: {},
            const.ATTR_REQUIRE_CODE: False,
        },
        const.ATTR_MASTER: {const.ATTR_ENABLED: False},
    }

    await handler.async_message_received(
        SimpleNamespace(payload=json.dumps({"command": const.COMMAND_ARM_AWAY}))
    )

    entity.async_alarm_arm_away.assert_awaited_once()
