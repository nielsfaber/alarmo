"""code_format must not depend on the alarm state."""

from typing import Any

import pytest

from tests.helpers import (
    assert_alarm_state,
    setup_alarmo_entry,
    patch_alarmo_integration_dependencies,
)
from tests.factories import AreaFactory

ALARM_ENTITY = "alarm_control_panel.test_area_1"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("arm_required", "disarm_required", "expected"),
    [(False, True, "number"), (True, False, "number"), (False, False, None)],
)
async def test_code_format_is_stable(
    hass: Any,
    enable_custom_integrations: Any,
    arm_required: bool,
    disarm_required: bool,
    expected: str | None,
) -> None:
    """code_format is the same while disarmed and armed."""
    area = AreaFactory.create_area(
        area_id="area_1",
        name="Test Area 1",
        modes=["armed_away"],
        armed_away_exit_time=0,
        code_arm_required=arm_required,
        code_disarm_required=disarm_required,
        code_mode_change_required=False,
    )
    storage, entry = setup_alarmo_entry(
        hass, areas=[area], sensors=[], entry_id="test_code_format"
    )
    with patch_alarmo_integration_dependencies(storage):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        assert_alarm_state(hass, ALARM_ENTITY, "disarmed")
        assert hass.states.get(ALARM_ENTITY).attributes["code_format"] == expected

        await hass.services.async_call(
            "alarm_control_panel",
            "alarm_arm_away",
            {"entity_id": ALARM_ENTITY, "code": "1234"},
            blocking=True,
        )
        await hass.async_block_till_done()

        assert_alarm_state(hass, ALARM_ENTITY, "armed_away")
        assert hass.states.get(ALARM_ENTITY).attributes["code_format"] == expected
