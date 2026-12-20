"""Forced arming must only bypass sensors that were open when it was forced."""

from typing import Any

import pytest

from tests.helpers import (
    advance_time,
    assert_alarm_state,
    setup_alarmo_entry,
    patch_alarmo_integration_dependencies,
)
from tests.factories import AreaFactory, SensorFactory

ALARM_ENTITY = "alarm_control_panel.test_area_1"
WINDOW = "binary_sensor.generic_area_1_window_sensor"
DOOR = "binary_sensor.generic_area_1_door_sensor"


def _setup(hass: Any):
    area = AreaFactory.create_area(area_id="area_1", name="Test Area 1")
    sensors = [
        SensorFactory.create_window_sensor(
            entity_id=WINDOW, modes=["armed_away"], use_exit_delay=False
        ),
        SensorFactory.create_door_sensor(entity_id=DOOR, modes=["armed_away"]),
    ]
    storage, entry = setup_alarmo_entry(
        hass, areas=[area], sensors=sensors, entry_id="test_force_arm_bypass"
    )
    return storage, entry


async def _force_arm(hass: Any) -> None:
    await hass.services.async_call(
        "alarmo",
        "arm",
        {"entity_id": ALARM_ENTITY, "code": "1234", "mode": "away", "force": True},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert_alarm_state(hass, ALARM_ENTITY, "arming")


@pytest.mark.asyncio
async def test_sensor_opened_during_exit_delay_is_not_bypassed(
    hass: Any, enable_custom_integrations: Any
) -> None:
    """A sensor that opens during the exit delay blocks arming despite force."""
    storage, entry = _setup(hass)
    with patch_alarmo_integration_dependencies(storage):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        hass.states.async_set(WINDOW, "on")
        hass.states.async_set(DOOR, "off")
        await hass.async_block_till_done()

        await _force_arm(hass)

        # door is left open during the exit delay, user never agreed to bypass it
        hass.states.async_set(DOOR, "on")
        await hass.async_block_till_done()
        await advance_time(hass, 11)

        state = hass.states.get(ALARM_ENTITY)
        assert state.state == "disarmed"
        assert DOOR in (state.attributes.get("open_sensors") or {})
        assert DOOR not in (state.attributes.get("bypassed_sensors") or [])


@pytest.mark.asyncio
async def test_sensor_open_when_forced_is_bypassed(
    hass: Any, enable_custom_integrations: Any
) -> None:
    """A sensor that was open when arming was forced is bypassed."""
    storage, entry = _setup(hass)
    with patch_alarmo_integration_dependencies(storage):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        hass.states.async_set(WINDOW, "on")
        hass.states.async_set(DOOR, "on")
        await hass.async_block_till_done()

        await _force_arm(hass)
        await advance_time(hass, 11)

        state = hass.states.get(ALARM_ENTITY)
        assert state.state == "armed_away"
        assert set(state.attributes["bypassed_sensors"]) == {WINDOW, DOOR}
