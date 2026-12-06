"""Test how sensor group trips during the exit delay are handled.

A group member tripping while the area is arming (e.g. the occupant
walking past a motion sensor on the way out) must not corroborate a
fellow member's trip once the area is armed. While still arming, such a
trip may corroborate a member without exit delay, so that arming is
aborted when the group threshold is met.
"""

from typing import Any

import pytest

from tests.helpers import (
    advance_time,
    cleanup_timers,
    assert_alarm_state,
    setup_alarmo_entry,
    patch_alarmo_integration_dependencies,
)
from tests.factories import AreaFactory, SensorFactory

ALARM_ENTITY = "alarm_control_panel.test_area_1"
SENSOR_DOOR = "binary_sensor.generic_area_1_door_sensor"
SENSOR_MOTION = "binary_sensor.generic_area_1_motion_sensor"
EXIT_TIME = 10
GROUP_TIMEOUT = 60


def get_sensors(door_uses_exit_delay: bool) -> list[dict[str, Any]]:
    """Door and motion sensor, both active in armed_away."""
    common = {
        "area": "area_1",
        "modes": ["armed_away"],
        "always_on": False,
        "auto_bypass": False,
        "auto_bypass_modes": [],
        "allow_open": False,
        "trigger_unavailable": False,
        "arm_on_close": False,
        "use_entry_delay": False,
    }
    return [
        SensorFactory.create_door_sensor(
            entity_id=SENSOR_DOOR,
            name="Generic Area 1 Door",
            use_exit_delay=door_uses_exit_delay,
            **common,
        ),
        SensorFactory.create_motion_sensor(
            entity_id=SENSOR_MOTION,
            name="Generic Area 1 Motion",
            use_exit_delay=True,
            **common,
        ),
    ]


def get_sensor_group() -> list[dict[str, Any]]:
    """Group with a timeout longer than the exit delay."""
    return [
        {
            "group_id": "group_1",
            "name": "Test Group",
            "entities": [SENSOR_DOOR, SENSOR_MOTION],
            "timeout": GROUP_TIMEOUT,
            "event_count": 2,
        }
    ]


def build_entry(hass: Any, door_uses_exit_delay: bool) -> tuple[Any, Any]:
    """Create the Alarmo config entry and storage for these tests."""
    area = AreaFactory.create_area(
        area_id="area_1", name="Test Area 1", armed_away_exit_time=EXIT_TIME
    )
    storage, entry = setup_alarmo_entry(
        hass,
        areas=[area],
        sensors=get_sensors(door_uses_exit_delay),
        entry_id="test_sensor_group_exit_delay",
        sensor_groups=get_sensor_group(),
    )
    return storage, entry


async def arm_away(hass: Any) -> None:
    """Initialise sensor states and start arming away."""
    for eid in [SENSOR_DOOR, SENSOR_MOTION]:
        hass.states.async_set(eid, "off")
        await hass.async_block_till_done()

    hass.states.async_set(ALARM_ENTITY, "disarmed")
    await hass.async_block_till_done()
    await hass.services.async_call(
        "alarmo",
        "arm",
        {"entity_id": ALARM_ENTITY, "code": "1234", "mode": "away"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert_alarm_state(hass, ALARM_ENTITY, "arming")


async def disarm(hass: Any) -> None:
    """Disarm and clean up timers."""
    await hass.services.async_call(
        "alarmo",
        "disarm",
        {"entity_id": ALARM_ENTITY, "code": "1234"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert_alarm_state(hass, ALARM_ENTITY, "disarmed")
    await cleanup_timers(hass)


@pytest.mark.asyncio
async def test_trip_during_exit_delay_does_not_corroborate_after_arming(
    hass: Any, enable_custom_integrations: Any
) -> None:
    """Motion trips during the exit delay, door trips once armed.

    The motion trip happened while leaving, so it must not count toward
    the group once arming has completed (regression from #1525).
    """
    storage, entry = build_entry(hass, door_uses_exit_delay=True)

    with patch_alarmo_integration_dependencies(storage):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        await arm_away(hass)

        # occupant walks past the motion sensor on the way out
        hass.states.async_set(SENSOR_MOTION, "on")
        await hass.async_block_till_done()
        hass.states.async_set(SENSOR_MOTION, "off")
        await hass.async_block_till_done()
        assert_alarm_state(hass, ALARM_ENTITY, "arming")

        await advance_time(hass, EXIT_TIME + 1)
        assert_alarm_state(hass, ALARM_ENTITY, "armed_away")

        # door trips well within the group timeout of the motion trip
        hass.states.async_set(SENSOR_DOOR, "on")
        await hass.async_block_till_done()
        await advance_time(hass, 1)
        assert_alarm_state(hass, ALARM_ENTITY, "armed_away")

        await disarm(hass)


@pytest.mark.asyncio
async def test_two_trips_after_arming_still_trigger(
    hass: Any, enable_custom_integrations: Any
) -> None:
    """Trips during the exit delay are dropped, later ones still count."""
    storage, entry = build_entry(hass, door_uses_exit_delay=True)

    with patch_alarmo_integration_dependencies(storage):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        await arm_away(hass)

        hass.states.async_set(SENSOR_MOTION, "on")
        await hass.async_block_till_done()
        hass.states.async_set(SENSOR_MOTION, "off")
        await hass.async_block_till_done()

        await advance_time(hass, EXIT_TIME + 1)
        assert_alarm_state(hass, ALARM_ENTITY, "armed_away")

        hass.states.async_set(SENSOR_MOTION, "on")
        await hass.async_block_till_done()
        hass.states.async_set(SENSOR_MOTION, "off")
        await hass.async_block_till_done()
        assert_alarm_state(hass, ALARM_ENTITY, "armed_away")

        hass.states.async_set(SENSOR_DOOR, "on")
        await hass.async_block_till_done()
        await advance_time(hass, 1)
        assert_alarm_state(hass, ALARM_ENTITY, "triggered")

        await disarm(hass)


@pytest.mark.asyncio
async def test_trip_during_exit_delay_corroborates_arming_abort(
    hass: Any, enable_custom_integrations: Any
) -> None:
    """While still arming, a member's trip corroborates a fellow member.

    The motion sensor uses the exit delay, the door does not. Motion
    trips first, then the door opens during the exit delay: the group
    threshold is met, so arming is aborted.
    """
    storage, entry = build_entry(hass, door_uses_exit_delay=False)

    with patch_alarmo_integration_dependencies(storage):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        await arm_away(hass)

        hass.states.async_set(SENSOR_MOTION, "on")
        await hass.async_block_till_done()
        hass.states.async_set(SENSOR_MOTION, "off")
        await hass.async_block_till_done()
        assert_alarm_state(hass, ALARM_ENTITY, "arming")

        hass.states.async_set(SENSOR_DOOR, "on")
        await hass.async_block_till_done()
        await advance_time(hass, 1)
        assert_alarm_state(hass, ALARM_ENTITY, "disarmed")

        await cleanup_timers(hass)
