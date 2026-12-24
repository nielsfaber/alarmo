"""Migration of legacy unique_ids to stable unique_ids in the entity registry."""

import pytest
from homeassistant.helpers import entity_registry as er

from tests.helpers import (
    setup_alarmo_entry,
    patch_alarmo_integration_dependencies,
)
from tests.factories import AreaFactory

PLATFORM = "alarm_control_panel"


def _add_legacy_entry(hass, entry, legacy_unique_id, entity_id):
    """Register an entity as created by an older Alarmo version."""
    registry = er.async_get(hass)
    registry.async_get_or_create(
        PLATFORM,
        "alarmo",
        legacy_unique_id,
        suggested_object_id=legacy_unique_id.split(".", 1)[1],
        config_entry=entry,
    )
    old_entity_id = registry.async_get_entity_id(PLATFORM, "alarmo", legacy_unique_id)
    if old_entity_id != entity_id:
        registry.async_update_entity(old_entity_id, new_entity_id=entity_id)


def _alarmo_entities(hass):
    return [
        ent
        for ent in er.async_get(hass).entities.values()
        if ent.platform == "alarmo" and ent.domain == PLATFORM
    ]


@pytest.mark.asyncio
async def test_area_with_custom_entity_id_is_migrated(hass, enable_custom_integrations):
    """An area whose entity_id was changed by the user keeps its entity_id."""
    area = AreaFactory.create_area(area_id="area_1", name="Test")
    storage, entry = setup_alarmo_entry(
        hass, areas=[area], sensors=[], entry_id="migrate_custom"
    )
    _add_legacy_entry(
        hass, entry, "alarm_control_panel.test", "alarm_control_panel.my_panel"
    )

    with patch_alarmo_integration_dependencies(storage):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        entities = _alarmo_entities(hass)
        assert len(entities) == 1
        assert entities[0].unique_id == "alarmo_area_area_1"
        assert entities[0].entity_id == "alarm_control_panel.my_panel"
        assert hass.states.get("alarm_control_panel.test") is None
        assert hass.states.get("alarm_control_panel.my_panel").state == "disarmed"

        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()


@pytest.mark.asyncio
async def test_custom_entity_id_survives_reload(hass, enable_custom_integrations):
    """A custom entity_id is not reverted to the name slug on reload."""
    area = AreaFactory.create_area(area_id="area_1", name="Test")
    storage, entry = setup_alarmo_entry(
        hass, areas=[area], sensors=[], entry_id="migrate_reload"
    )
    _add_legacy_entry(
        hass, entry, "alarm_control_panel.test", "alarm_control_panel.my_panel"
    )

    with patch_alarmo_integration_dependencies(storage):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()

        entities = _alarmo_entities(hass)
        assert len(entities) == 1
        assert entities[0].unique_id == "alarmo_area_area_1"
        assert entities[0].entity_id == "alarm_control_panel.my_panel"
        assert hass.states.get("alarm_control_panel.test") is None
        assert hass.states.get("alarm_control_panel.my_panel").state == "disarmed"

        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()


@pytest.mark.asyncio
async def test_master_with_custom_entity_id_is_migrated(
    hass, enable_custom_integrations
):
    """The master whose entity_id was changed by the user keeps its entity_id."""
    storage, entry = setup_alarmo_entry(
        hass,
        areas=[AreaFactory.create_area(), AreaFactory.create_area_2()],
        sensors=[],
        entry_id="migrate_master",
        master_enabled=True,
    )
    _add_legacy_entry(
        hass, entry, "alarm_control_panel.master", "alarm_control_panel.house"
    )

    with patch_alarmo_integration_dependencies(storage):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        registry = er.async_get(hass)
        assert (
            registry.async_get_entity_id(PLATFORM, "alarmo", "alarmo_master")
            == "alarm_control_panel.house"
        )
        assert hass.states.get("alarm_control_panel.master") is None
        assert len(_alarmo_entities(hass)) == 3

        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()


@pytest.mark.asyncio
async def test_suffixed_entity_id_is_restored(hass, enable_custom_integrations):
    """An entity_id with a collision suffix (e.g. test_2) is renamed to the slug."""
    area = AreaFactory.create_area(area_id="area_1", name="Test")
    storage, entry = setup_alarmo_entry(
        hass, areas=[area], sensors=[], entry_id="migrate_suffix"
    )
    er.async_get(hass).async_get_or_create(
        PLATFORM,
        "alarmo",
        "alarmo_area_area_1",
        suggested_object_id="test_2",
        config_entry=entry,
    )

    with patch_alarmo_integration_dependencies(storage):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        entities = _alarmo_entities(hass)
        assert len(entities) == 1
        assert entities[0].entity_id == "alarm_control_panel.test"

        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()


@pytest.mark.asyncio
async def test_migrated_custom_entity_id_is_kept(hass, enable_custom_integrations):
    """An entry with the stable unique_id is not renamed back to the slug."""
    area = AreaFactory.create_area(area_id="area_1", name="Test")
    storage, entry = setup_alarmo_entry(
        hass, areas=[area], sensors=[], entry_id="migrate_kept"
    )
    er.async_get(hass).async_get_or_create(
        PLATFORM,
        "alarmo",
        "alarmo_area_area_1",
        suggested_object_id="my_panel",
        config_entry=entry,
    )

    with patch_alarmo_integration_dependencies(storage):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        entities = _alarmo_entities(hass)
        assert len(entities) == 1
        assert entities[0].entity_id == "alarm_control_panel.my_panel"
        assert hass.states.get("alarm_control_panel.my_panel").state == "disarmed"

        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()


@pytest.mark.asyncio
async def test_entity_of_other_integration_is_not_migrated(
    hass, enable_custom_integrations
):
    """An entity of another integration at the name slug is left alone."""
    area = AreaFactory.create_area(area_id="area_1", name="Test")
    storage, entry = setup_alarmo_entry(
        hass, areas=[area], sensors=[], entry_id="migrate_other"
    )
    registry = er.async_get(hass)
    registry.async_get_or_create(
        PLATFORM, "other", "other_panel", suggested_object_id="test"
    )

    with patch_alarmo_integration_dependencies(storage):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        other = registry.async_get("alarm_control_panel.test")
        assert other.platform == "other"
        assert other.unique_id == "other_panel"
        entities = _alarmo_entities(hass)
        assert len(entities) == 1
        assert entities[0].unique_id == "alarmo_area_area_1"
        assert entities[0].entity_id == "alarm_control_panel.test_2"
        assert hass.states.get("alarm_control_panel.test_2").state == "disarmed"

        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()


@pytest.mark.asyncio
async def test_suffixed_entity_id_is_kept_when_slug_is_taken(
    hass, enable_custom_integrations
):
    """A suffixed entity_id is kept if the slug is owned by another entity."""
    area = AreaFactory.create_area(area_id="area_1", name="Test")
    storage, entry = setup_alarmo_entry(
        hass, areas=[area], sensors=[], entry_id="migrate_taken"
    )
    registry = er.async_get(hass)
    registry.async_get_or_create(
        PLATFORM, "other", "other_panel", suggested_object_id="test"
    )
    registry.async_get_or_create(
        PLATFORM,
        "alarmo",
        "alarmo_area_area_1",
        suggested_object_id="test_2",
        config_entry=entry,
    )

    with patch_alarmo_integration_dependencies(storage):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        entities = _alarmo_entities(hass)
        assert len(entities) == 1
        assert entities[0].entity_id == "alarm_control_panel.test_2"
        assert hass.states.get("alarm_control_panel.test_2").state == "disarmed"

        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()


@pytest.mark.asyncio
async def test_legacy_entry_wins_over_entry_created_by_v1_10_20(
    hass, enable_custom_integrations
):
    """After a downgrade from v1.10.20, the working legacy entry is kept.

    v1.10.20 created a second entry with the stable unique_id at the slug,
    while the user's entry (custom entity_id) kept the legacy unique_id.
    """
    area = AreaFactory.create_area(area_id="1778500945", name="Alarmo")
    storage, entry = setup_alarmo_entry(
        hass, areas=[area], sensors=[], entry_id="migrate_downgrade"
    )
    _add_legacy_entry(
        hass, entry, "alarm_control_panel.alarmo", "alarm_control_panel.alarmanlage"
    )
    er.async_get(hass).async_get_or_create(
        PLATFORM,
        "alarmo",
        "alarmo_area_1778500945",
        suggested_object_id="alarmo",
        config_entry=entry,
    )
    assert len(_alarmo_entities(hass)) == 2

    with patch_alarmo_integration_dependencies(storage):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        entities = _alarmo_entities(hass)
        assert len(entities) == 1
        assert entities[0].unique_id == "alarmo_area_1778500945"
        assert entities[0].entity_id == "alarm_control_panel.alarmanlage"
        assert hass.states.get("alarm_control_panel.alarmo") is None
        assert hass.states.get("alarm_control_panel.alarmanlage").state == "disarmed"

        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        entities = _alarmo_entities(hass)
        assert len(entities) == 1
        assert entities[0].entity_id == "alarm_control_panel.alarmanlage"

        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
