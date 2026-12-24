"""Reloading the Alarmo config entry must leave exactly one working Alarmo behind."""

import asyncio
import datetime
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.core import CoreState
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import DATA_DISPATCHER
from homeassistant.components.alarm_control_panel import DATA_COMPONENT
from pytest_homeassistant_custom_component.common import async_mock_service

from tests.helpers import (
    advance_time,
    cleanup_timers,
    assert_alarm_state,
    setup_alarmo_entry,
    patch_alarmo_integration_dependencies,
)
from tests.factories import AreaFactory, SensorFactory, SensorGroupFactory
from custom_components.alarmo import const
from custom_components.alarmo.mqtt import ATTR_MQTT, CONF_COMMAND_TOPIC, MqttHandler

ALARM_ENTITY = "alarm_control_panel.test_area_1"


@pytest.fixture(autouse=True)
def expected_lingering_timers():
    """Fix expected lingering timers for tests."""
    return True


async def _reload(hass: Any, entry_id: str) -> None:
    """Reload the Alarmo config entry and wait until it is set up again."""
    assert await hass.config_entries.async_reload(entry_id)
    await hass.async_block_till_done()


@pytest.mark.asyncio
async def test_armed_state_is_kept_across_reload(
    hass: Any, enable_custom_integrations: Any
):
    """An armed area must still be armed after the config entry is reloaded.

    Since Home Assistant 2026.11 restore-state is looked up by entity registry id,
    so the registry entry has to survive the reload for the state to be restored.
    Older Home Assistant versions look it up by entity_id, which is why the
    registry id is asserted separately.
    """
    area = AreaFactory.create_area(
        area_id="area_1", modes=["armed_away"], armed_away_exit_time=0
    )
    storage, entry = setup_alarmo_entry(
        hass, areas=[area], sensors=[], entry_id="reload_keeps_state"
    )

    with patch_alarmo_integration_dependencies(storage):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        await hass.services.async_call(
            "alarmo",
            "arm",
            {"entity_id": ALARM_ENTITY, "code": "1234"},
            blocking=True,
        )
        await advance_time(hass, 1)
        assert_alarm_state(hass, ALARM_ENTITY, "armed_away")
        registry = er.async_get(hass)
        registry_id = registry.async_get(ALARM_ENTITY).id

        await _reload(hass, entry.entry_id)

        assert registry.async_get(ALARM_ENTITY).id == registry_id
        assert_alarm_state(hass, ALARM_ENTITY, "armed_away")
        await cleanup_timers(hass)


@pytest.mark.asyncio
async def test_reload_does_not_duplicate_handlers(
    hass: Any, enable_custom_integrations: Any
):
    """Each command must be handled once, no matter how often Alarmo was reloaded.

    The handlers used to unsubscribe only in __del__, which never ran because the
    dispatcher kept their callbacks alive, so every reload added another copy.
    """
    area = AreaFactory.create_area(area_id="area_1")
    storage, entry = setup_alarmo_entry(
        hass, areas=[area], sensors=[], entry_id="reload_no_duplicates"
    )

    events: list[Any] = []
    hass.bus.async_listen("alarmo_failed_to_arm", events.append)

    async def count_events_for_one_command() -> int:
        """Disarm while disarmed: fires one event per live event handler."""
        events.clear()
        await hass.services.async_call(
            "alarm_control_panel",
            "alarm_disarm",
            {"entity_id": ALARM_ENTITY, "code": "1234"},
            blocking=True,
        )
        await hass.async_block_till_done()
        return len(events)

    with patch_alarmo_integration_dependencies(storage):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert await count_events_for_one_command() == 1

        for _ in range(3):
            await _reload(hass, entry.entry_id)
            assert await count_events_for_one_command() == 1


@pytest.mark.asyncio
async def test_entity_survives_repeated_reloads(
    hass: Any, enable_custom_integrations: Any
):
    """The area entity must exist, with the same registry entry, after every reload."""
    area = AreaFactory.create_area(area_id="area_1")
    storage, entry = setup_alarmo_entry(
        hass, areas=[area], sensors=[], entry_id="reload_keeps_entity"
    )

    with patch_alarmo_integration_dependencies(storage):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        registry = er.async_get(hass)
        registry_id = registry.async_get(ALARM_ENTITY).id

        for _ in range(3):
            await _reload(hass, entry.entry_id)

            assert_alarm_state(hass, ALARM_ENTITY, "disarmed")
            assert registry.async_get(ALARM_ENTITY).id == registry_id
            # The entity must live on the platform Home Assistant currently tracks
            # for this entry, otherwise the next unload cannot remove it.
            alarm_entity = hass.data[const.DOMAIN]["areas"]["area_1"]
            current_platform = hass.data[DATA_COMPONENT]._platforms[entry.entry_id]
            assert alarm_entity.platform is current_platform
            assert ALARM_ENTITY in current_platform.entities


@pytest.mark.asyncio
async def test_reload_while_arming_resumes_exit_delay(
    hass: Any, enable_custom_integrations: Any
):
    """A reload during the exit delay must come back arming and then arm."""
    area = AreaFactory.create_area(area_id="area_1", modes=["armed_away"])
    storage, entry = setup_alarmo_entry(
        hass, areas=[area], sensors=[], entry_id="reload_while_arming"
    )

    with patch_alarmo_integration_dependencies(storage):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        await hass.services.async_call(
            "alarmo",
            "arm",
            {"entity_id": ALARM_ENTITY, "code": "1234"},
            blocking=True,
        )
        await hass.async_block_till_done()
        assert_alarm_state(hass, ALARM_ENTITY, "arming")

        await _reload(hass, entry.entry_id)
        assert_alarm_state(hass, ALARM_ENTITY, "arming")

        await advance_time(hass, 11)
        assert_alarm_state(hass, ALARM_ENTITY, "armed_away")
        await cleanup_timers(hass)


@pytest.mark.asyncio
async def test_reload_with_master_and_two_areas(
    hass: Any, enable_custom_integrations: Any
):
    """Both area entities and the master must survive repeated reloads."""
    areas = [
        AreaFactory.create_area(area_id="area_1", name="Test Area 1"),
        AreaFactory.create_area(area_id="area_2", name="Test Area 2"),
    ]
    storage, entry = setup_alarmo_entry(
        hass,
        areas=areas,
        sensors=[],
        entry_id="reload_with_master",
        master_enabled=True,
    )
    entities = [
        "alarm_control_panel.test_area_1",
        "alarm_control_panel.test_area_2",
        "alarm_control_panel.master",
    ]

    with patch_alarmo_integration_dependencies(storage):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        registry = er.async_get(hass)
        registry_ids = {e: registry.async_get(e).id for e in entities}

        for _ in range(3):
            await _reload(hass, entry.entry_id)

            for entity_id in entities:
                assert_alarm_state(hass, entity_id, "disarmed")
                assert registry.async_get(entity_id).id == registry_ids[entity_id]
            assert not [
                e
                for e in registry.entities
                if e.startswith("alarm_control_panel.")
                and e.endswith("_2")
                and e not in entities
            ]


def _alarmo_listener_counts(hass: Any) -> dict[str, int]:
    """Count the dispatcher listeners per Alarmo signal."""
    return {
        str(signal): len(targets)
        for signal, targets in hass.data.get(DATA_DISPATCHER, {}).items()
        if str(signal).startswith("alarmo_")
    }


@pytest.mark.asyncio
async def test_reload_does_not_leak_dispatcher_listeners(
    hass: Any, enable_custom_integrations: Any
):
    """No Alarmo signal may gain listeners across reloads, master included."""
    areas = [
        AreaFactory.create_area(area_id="area_1", name="Test Area 1"),
        AreaFactory.create_area(area_id="area_2", name="Test Area 2"),
    ]
    storage, entry = setup_alarmo_entry(
        hass,
        areas=areas,
        sensors=[],
        entry_id="reload_no_listener_leak",
        master_enabled=True,
    )

    with patch_alarmo_integration_dependencies(storage):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert hass.states.get("alarm_control_panel.master") is not None
        before = _alarmo_listener_counts(hass)

        for _ in range(3):
            await _reload(hass, entry.entry_id)

        assert _alarmo_listener_counts(hass) == before


@pytest.mark.asyncio
async def test_reload_does_not_duplicate_actions(
    hass: Any, enable_custom_integrations: Any
):
    """Arming and disarming must run each configured action once after reloads."""
    area = AreaFactory.create_area(
        area_id="area_1", modes=["armed_away"], armed_away_exit_time=0
    )
    storage, entry = setup_alarmo_entry(
        hass, areas=[area], sensors=[], entry_id="reload_no_duplicate_actions"
    )

    def automation(automation_type: str, event: str, service: str) -> dict[str, Any]:
        return {
            "enabled": True,
            "type": automation_type,
            "triggers": [{"event": event, "area": "area_1", "modes": []}],
            "actions": [
                {"service": f"test.{service}", "entity_id": None, "data": {}},
            ],
        }

    automations = {
        "1": automation("notification", "armed", "armed_notification"),
        "2": automation("notification", "disarmed", "disarmed_notification"),
        "3": automation("action", "disarmed", "disarmed_action"),
    }
    calls = {
        service: async_mock_service(hass, "test", service)
        for service in (
            "armed_notification",
            "disarmed_notification",
            "disarmed_action",
        )
    }

    async def count_calls_for_one_cycle() -> dict[str, int]:
        """Arm and disarm once, and count the calls per action."""
        for service_calls in calls.values():
            service_calls.clear()
        await hass.services.async_call(
            "alarmo", "arm", {"entity_id": ALARM_ENTITY, "code": "1234"}, blocking=True
        )
        await advance_time(hass, 1)
        assert_alarm_state(hass, ALARM_ENTITY, "armed_away")
        await hass.services.async_call(
            "alarmo",
            "disarm",
            {"entity_id": ALARM_ENTITY, "code": "1234"},
            blocking=True,
        )
        await hass.async_block_till_done()
        assert_alarm_state(hass, ALARM_ENTITY, "disarmed")
        return {service: len(service_calls) for service, service_calls in calls.items()}

    once = dict.fromkeys(calls, 1)
    with (
        patch_alarmo_integration_dependencies(storage),
        patch.object(storage, "async_get_automations", return_value=automations),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert await count_calls_for_one_cycle() == once

        for _ in range(3):
            await _reload(hass, entry.entry_id)
            assert await count_calls_for_one_cycle() == once

        await cleanup_timers(hass)


@pytest.mark.asyncio
async def test_reload_disconnects_sensor_group_listener(
    hass: Any, enable_custom_integrations: Any
):
    """After a reload only the new handler may record sensor group events.

    The sensors are not used in the armed mode, so only the group listener (and
    not the regular sensor listener) reacts to them.
    """
    door, window = "binary_sensor.door", "binary_sensor.window"
    area = AreaFactory.create_area(
        area_id="area_1", modes=["armed_away"], armed_away_exit_time=0
    )
    sensors = [
        SensorFactory.create_door_sensor(entity_id=entity_id, modes=["armed_home"])
        for entity_id in (door, window)
    ]
    group = SensorGroupFactory.create_sensor_group(entities=[door, window])
    storage, entry = setup_alarmo_entry(
        hass,
        areas=[area],
        sensors=sensors,
        sensor_groups=[group],
        entry_id="reload_group_listener",
    )
    hass.states.async_set(door, "off")
    hass.states.async_set(window, "off")

    with patch_alarmo_integration_dependencies(storage):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        old_handler = hass.data[const.DOMAIN]["sensor_handler"]

        await _reload(hass, entry.entry_id)
        new_handler = hass.data[const.DOMAIN]["sensor_handler"]
        assert new_handler is not old_handler

        await hass.services.async_call(
            "alarmo", "arm", {"entity_id": ALARM_ENTITY, "code": "1234"}, blocking=True
        )
        await advance_time(hass, 1)
        assert_alarm_state(hass, ALARM_ENTITY, "armed_away")

        hass.states.async_set(door, "on")
        await hass.async_block_till_done()

        assert door in new_handler._group_events["group_1"]
        assert old_handler._group_events == {}
        await cleanup_timers(hass)


@pytest.mark.asyncio
async def test_reload_cancels_pending_sensor_timers(
    hass: Any, enable_custom_integrations: Any
):
    """A sensor timer started before a reload must not fire after it."""
    area = AreaFactory.create_area(area_id="area_1")
    storage, entry = setup_alarmo_entry(
        hass, areas=[area], sensors=[], entry_id="reload_cancels_timers"
    )

    with patch_alarmo_integration_dependencies(storage):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        sensor_handler = hass.data[const.DOMAIN]["sensor_handler"]
        callback = MagicMock()
        sensor_handler._start_entity_timer(
            sensor_handler._arm_timers,
            "binary_sensor.door",
            datetime.timedelta(seconds=5),
            callback,
        )

        await _reload(hass, entry.entry_id)
        await advance_time(hass, 10)

        callback.assert_not_called()
        assert sensor_handler._arm_timers == {}


@pytest.mark.asyncio
async def test_unload_before_startup_does_not_revive_sensor_handler(
    hass: Any, enable_custom_integrations: Any
):
    """A handler unloaded before HA finished starting must not set itself up later."""
    area = AreaFactory.create_area(area_id="area_1")
    storage, entry = setup_alarmo_entry(
        hass, areas=[area], sensors=[], entry_id="unload_before_startup"
    )
    hass.set_state(CoreState.not_running)

    with patch_alarmo_integration_dependencies(storage):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        sensor_handler = hass.data[const.DOMAIN]["sensor_handler"]

        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()

        # Finishing startup fires EVENT_HOMEASSISTANT_STARTED
        await hass.async_start()
        await hass.async_block_till_done()

        assert sensor_handler._subscriptions == []
        assert _alarmo_listener_counts(hass).get("alarmo_sensors_updated", 0) == 0


@pytest.mark.asyncio
async def test_mqtt_subscription_finishing_after_unload_is_dropped(hass: Any):
    """A command-topic subscription that completes after unload must be undone."""
    handler = object.__new__(MqttHandler)
    handler.hass = hass
    handler._subscribed_topics = []
    handler._subscriptions = []
    handler._unloaded = False
    handler._config = {
        ATTR_MQTT: {const.ATTR_ENABLED: True, CONF_COMMAND_TOPIC: "alarmo/command"}
    }

    release = asyncio.Event()
    unsubscribe = MagicMock()

    async def slow_subscribe(*_args: Any, **_kwargs: Any):
        await release.wait()
        return unsubscribe

    with patch("custom_components.alarmo.mqtt.mqtt.async_subscribe", slow_subscribe):
        task = hass.async_create_task(handler._async_subscribe_topics())
        await asyncio.sleep(0)

        handler.async_unload()
        release.set()
        await task

    unsubscribe.assert_called_once()
    assert handler._subscribed_topics == []


@pytest.mark.asyncio
async def test_startup_evaluation_for_removed_area_is_ignored(
    hass: Any, enable_custom_integrations: Any
):
    """The startup evaluation must not fail once its area is gone (after unload)."""
    area = AreaFactory.create_area(area_id="area_1")
    storage, entry = setup_alarmo_entry(
        hass, areas=[area], sensors=[], entry_id="startup_eval_removed_area"
    )

    with patch_alarmo_integration_dependencies(storage):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        sensor_handler = hass.data[const.DOMAIN]["sensor_handler"]

        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()

        await sensor_handler._async_evaluate_armed_state_on_startup("area_1")
