"""Offline tests for persistent IBH accounting and HA entity registration."""

from typing import Any
from unittest.mock import Mock

import pytest
from homeassistant.components.sensor import SensorStateClass
from homeassistant.const import CONF_DEVICE_ID, CONF_SENSORS

from custom_components.midea_ac_lan.const import DEVICES, DOMAIN
from custom_components.midea_ac_lan.ibh_counter import IbhPersistentCounter
from custom_components.midea_ac_lan.sensor import (
    MideaIbhPersistentSensor,
    async_setup_entry,
)


def test_persistence_across_sessions_and_reload() -> None:
    """Restore a checkpoint without adding the old session a second time."""
    counter = IbhPersistentCounter()
    assert counter.observe("a", 10)
    assert counter.observe("a", 20)
    restored = IbhPersistentCounter()
    restored.restore(counter.checkpoint())
    assert restored.observe("a", 20)
    assert restored.total == 20
    assert restored.observe("a", 25)
    assert restored.total == 25
    assert restored.observe("b", 5)
    assert restored.total == 30
    assert restored.observe("b", 5)
    assert restored.total == 30


@pytest.mark.parametrize("value", [None, True, -1, float("nan"), float("inf"), "2"])
def test_invalid_observation(value: object) -> None:
    """Never alter settled totals for invalid values."""
    counter = IbhPersistentCounter()
    assert counter.observe("a", 10)
    assert not counter.observe("a", value)
    assert counter.total == 10


def test_same_session_regression_is_not_a_reset() -> None:
    """Reject backwards raw values without altering the checkpoint."""
    counter = IbhPersistentCounter()
    assert counter.observe("a", 10)
    assert not counter.observe("a", 5)
    assert counter.observe("a", 15)
    assert counter.total == 15


@pytest.mark.parametrize(
    "data",
    [
        None,
        {},
        {"total": 1, "last_value": 2, "session": "a"},
        {"total": 10, "last_value": True, "session": "a"},
        {"total": 10, "last_value": 2, "session": ""},
    ],
)
def test_invalid_checkpoint(data: object) -> None:
    """Do not restore malformed or inconsistent persistence data."""
    counter = IbhPersistentCounter()
    counter.restore(data)
    assert counter.total is None


def controller(attributes: dict[str, Any]) -> Mock:
    """Build a synthetic controller."""
    device = Mock()
    device.device_type = 0xC3
    device.device_id = 1
    device.name = "Offline C3"
    device.model = "17100007"
    device.subtype = 0
    device.available = True
    device.attributes = attributes
    device.get_attribute.side_effect = lambda key: attributes.get(key)
    return device


@pytest.mark.parametrize("has_session", [True, False])
async def test_registration(has_session: bool) -> None:
    """Require source and session attributes before creating persistent sensors."""
    source = "ibh1_estimated_energy"
    key = "ibh1_cumulative_estimated_energy"
    attributes: dict[str, Any] = {source: None}
    if has_session:
        attributes["ibh_runtime_session"] = None
    device = controller(attributes)
    hass = Mock()
    hass.data = {DOMAIN: {DEVICES: {1: device}}}
    entry = Mock()
    entry.data = {CONF_DEVICE_ID: 1}
    entry.options = {CONF_SENSORS: [key]}
    add = Mock()
    await async_setup_entry(hass, entry, add)
    entities = add.call_args.args[0]
    assert len(entities) == int(has_session)
    if has_session:
        assert isinstance(entities[0], MideaIbhPersistentSensor)
        assert entities[0].state_class is SensorStateClass.TOTAL_INCREASING
        assert entities[0].native_value is None


def test_entity_session_updates() -> None:
    """Consume paired updates and expose native-unit restore metadata."""
    key = "ibh1_cumulative_estimated_energy"
    source = "ibh1_estimated_energy"
    entity = MideaIbhPersistentSensor(controller({}), key)
    entity._active = True
    entity.schedule_update_if_running = Mock()
    entity._async_apply_counter({"ibh_runtime_session": "a", source: 0.5})
    assert entity.native_value == 0.5
    entity._async_apply_counter({"ibh_runtime_session": "a", source: 1.0})
    assert entity.native_value == 1
    restored = MideaIbhPersistentSensor(controller({}), key)
    restored._counter.restore(entity.extra_state_attributes["ibh_counter_checkpoint"])
    restored._active = True
    restored.schedule_update_if_running = Mock()
    restored._async_apply_counter({"ibh_runtime_session": "b"})
    assert restored.native_value is None
    restored._async_apply_counter({"ibh_runtime_session": "b", source: 0.25})
    assert restored.native_value == 1.25
    restored._async_apply_counter({"ibh_runtime_session": None, source: None})
    assert restored.native_value is None
    assert restored._counter.total == 1.25
