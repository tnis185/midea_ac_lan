"""Model 17100007 diagnostic sensor registration and state semantics."""

from typing import Any
from unittest.mock import Mock

import pytest
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.const import CONF_DEVICE_ID, CONF_SENSORS, Platform
from homeassistant.helpers.entity import EntityCategory

from custom_components.midea_ac_lan import binary_sensor, sensor
from custom_components.midea_ac_lan.const import DEVICES, DOMAIN, supports_device

C3 = 0xC3
DIAGNOSTIC_SENSORS = (
    "ibh1_total_run_time",
    "ibh2_total_run_time",
    "ibh1_total_run_time_20a0_raw",
    "ibh2_total_run_time_20a0_raw",
    "zone1_curve_type",
    "zone2_curve_type",
)


def controller(attributes: dict[str, Any]) -> Mock:
    """Build an offline controller without a network connection."""
    device = Mock()
    device.device_type = C3
    device.device_id = 1
    device.name = "Offline C3"
    device.model = "17100007"
    device.subtype = 0
    device.available = True
    device.attributes = attributes
    device.get_attribute.side_effect = lambda attr: attributes.get(str(attr))
    return device


@pytest.mark.parametrize("key", DIAGNOSTIC_SENSORS)
def test_raw_diagnostic_metadata(key: str) -> None:
    """Do not assign unverified time units or long-term statistic classes."""
    attributes: dict[str, Any] = {key: 0}
    entity = sensor.MideaSensor(controller(attributes), key)
    config = entity._config
    assert config["type"] is Platform.SENSOR
    assert config["required_attribute"] == key
    assert supports_device("17100007", 0, config)
    assert not supports_device("17100003", 0, config)
    assert not config.get("default")
    assert entity.entity_category is EntityCategory.DIAGNOSTIC
    assert entity.native_unit_of_measurement is None
    assert entity.state_class is None
    assert entity.device_class is None
    assert entity.native_value == 0
    attributes[key] = 5
    assert entity.native_value == 5
    attributes[key] = None
    assert entity.native_value is None


@pytest.mark.parametrize("value", [True, False, None])
@pytest.mark.parametrize("key", ["defrost_state", "sv3_open", "ibh1_on", "ibh2_on"])
def test_output_sensor_state(key: str, value: bool | None) -> None:
    """Keep unknown states unknown, reusing existing SV3 and IBH entities."""
    entity = binary_sensor.MideaBinarySensor(controller({key: value}), key)
    assert entity.is_on is value
    assert entity.unique_id == f"{DOMAIN}.1_{key}"
    if key == "defrost_state":
        assert entity.entity_category is EntityCategory.DIAGNOSTIC
        assert entity._config["required_attribute"] == key
        assert supports_device("17100007", 0, entity._config)
        assert not supports_device("17100003", 0, entity._config)


@pytest.mark.parametrize(
    ("model", "has_attributes", "opt_in", "expected"),
    [
        ("17100007", False, True, 0),
        ("17100007", True, False, 0),
        ("17100003", True, True, 0),
        ("17100007", True, True, 7),
    ],
)
async def test_diagnostic_registration(
    model: str,
    has_attributes: bool,
    opt_in: bool,
    expected: int,
) -> None:
    """Require model support, a matching library attribute and user opt-in."""
    attributes: dict[str, Any] = {}
    if has_attributes:
        attributes.update(dict.fromkeys(DIAGNOSTIC_SENSORS, 0))
        attributes["defrost_state"] = False
    device = controller(attributes)
    device.model = model
    hass = Mock()
    hass.data = {DOMAIN: {DEVICES: {1: device}}}
    entry = Mock()
    entry.data = {CONF_DEVICE_ID: 1}
    entry.options = {
        CONF_SENSORS: [*DIAGNOSTIC_SENSORS, "defrost_state"] if opt_in else [],
    }
    add = Mock()
    await sensor.async_setup_entry(hass, entry, add)
    sensors = add.call_args.args[0]
    await binary_sensor.async_setup_entry(hass, entry, add)
    binary_sensors = add.call_args.args[0]
    assert len(sensors) + len(binary_sensors) == expected
    if expected:
        assert {entity._entity_key for entity in sensors} == set(DIAGNOSTIC_SENSORS)
        assert all(entity.native_value == 0 for entity in sensors)
        assert len(binary_sensors) == 1
        assert binary_sensors[0].is_on is False


SV3_ESTIMATE_SENSORS = (
    "sv3_estimated_angle",
    "sv3_estimated_percent",
    "sv3_current_command_duration",
    "sv3_last_opening_duration",
    "sv3_last_closing_duration",
)


@pytest.mark.parametrize(
    ("key", "unit", "device_class"),
    [
        ("sv3_estimated_angle", "°", None),
        ("sv3_estimated_percent", "%", None),
        ("sv3_current_command_duration", "s", SensorDeviceClass.DURATION),
        ("sv3_last_opening_duration", "s", SensorDeviceClass.DURATION),
        ("sv3_last_closing_duration", "s", SensorDeviceClass.DURATION),
    ],
)
def test_sv3_estimate_metadata(
    key: str,
    unit: str,
    device_class: SensorDeviceClass | None,
) -> None:
    """Read estimated telemetry with explicit units and no statistic class."""
    attributes: dict[str, Any] = {key: None}
    entity = sensor.MideaSensor(controller(attributes), key)
    config = entity._config
    assert config["type"] is Platform.SENSOR
    assert config["required_attribute"] == key
    assert supports_device("17100007", 0, config)
    assert not supports_device("17100003", 0, config)
    assert not config.get("default")
    assert entity.entity_category is EntityCategory.DIAGNOSTIC
    assert entity.native_unit_of_measurement == unit
    assert entity.device_class is device_class
    assert entity.state_class is None
    assert entity.native_value is None
    for value in (0, 25.5, None):
        attributes[key] = value
        assert entity.native_value == value


@pytest.mark.parametrize("value", [True, False, None])
def test_sv3_calibration_state(value: bool | None) -> None:
    """Distinguish disabled, uncalibrated and estimated position states."""
    key = "sv3_position_calibrated"
    entity = binary_sensor.MideaBinarySensor(controller({key: value}), key)
    assert entity.is_on is value
    assert entity.entity_category is EntityCategory.DIAGNOSTIC
    assert entity._config["required_attribute"] == key
    assert supports_device("17100007", 0, entity._config)
    assert not supports_device("17100003", 0, entity._config)
    assert not entity._config.get("default")


@pytest.mark.parametrize(
    ("model", "has_attributes", "opt_in", "expected"),
    [
        ("17100007", False, True, 0),
        ("17100007", True, False, 0),
        ("17100003", True, True, 0),
        ("17100007", True, True, 6),
    ],
)
async def test_sv3_estimate_registration(
    model: str,
    has_attributes: bool,
    opt_in: bool,
    expected: int,
) -> None:
    """Register estimates only on opted-in supported library versions."""
    attributes: dict[str, Any] = {}
    if has_attributes:
        attributes.update(dict.fromkeys(SV3_ESTIMATE_SENSORS))
        attributes["sv3_position_calibrated"] = None
    device = controller(attributes)
    device.model = model
    hass = Mock()
    hass.data = {DOMAIN: {DEVICES: {1: device}}}
    entry = Mock()
    entry.data = {CONF_DEVICE_ID: 1}
    entry.options = {
        CONF_SENSORS: (
            [*SV3_ESTIMATE_SENSORS, "sv3_position_calibrated"] if opt_in else []
        ),
    }
    add = Mock()
    await sensor.async_setup_entry(hass, entry, add)
    sensors = add.call_args.args[0]
    await binary_sensor.async_setup_entry(hass, entry, add)
    binary_sensors = add.call_args.args[0]
    assert len(sensors) + len(binary_sensors) == expected
    if expected:
        assert {entity._entity_key for entity in sensors} == set(SV3_ESTIMATE_SENSORS)
        assert all(entity.native_value is None for entity in sensors)
        assert len(binary_sensors) == 1
        assert binary_sensors[0].is_on is None


@pytest.mark.parametrize(
    ("key", "unit", "device_class"),
    [
        ("ibh1_observed_runtime", "s", SensorDeviceClass.DURATION),
        ("ibh1_estimated_energy", "kWh", SensorDeviceClass.ENERGY),
        (
            "ibh1_current_operation_duration",
            "s",
            SensorDeviceClass.DURATION,
        ),
        (
            "ibh1_last_operation_duration",
            "s",
            SensorDeviceClass.DURATION,
        ),
        ("ibh2_observed_runtime", "s", SensorDeviceClass.DURATION),
        ("ibh2_estimated_energy", "kWh", SensorDeviceClass.ENERGY),
        (
            "ibh2_current_operation_duration",
            "s",
            SensorDeviceClass.DURATION,
        ),
        (
            "ibh2_last_operation_duration",
            "s",
            SensorDeviceClass.DURATION,
        ),
    ],
)
def test_ibh_accounting_metadata(
    key: str,
    unit: str,
    device_class: SensorDeviceClass,
) -> None:
    """Expose session estimates without claiming persistent meter totals."""
    attributes: dict[str, Any] = {key: None}
    entity = sensor.MideaSensor(controller(attributes), key)
    assert entity.native_unit_of_measurement == unit
    assert entity.device_class is device_class
    assert entity.state_class is None
    assert entity.entity_category is EntityCategory.DIAGNOSTIC
    assert supports_device("17100007", 0, entity._config)
    assert not supports_device("17100003", 0, entity._config)
    assert not entity._config.get("default")
    for value in (None, 0, 0.125):
        attributes[key] = value
        assert entity.native_value == value


@pytest.mark.parametrize("key", ["ibh1_runtime_fresh", "ibh2_runtime_fresh"])
@pytest.mark.parametrize("value", [None, False, True])
def test_ibh_accounting_freshness(key: str, value: bool | None) -> None:
    """Keep disabled, stale and fresh accounting states distinct."""
    entity = binary_sensor.MideaBinarySensor(controller({key: value}), key)
    assert entity.is_on is value
    assert entity._config["required_attribute"] == key
    assert not entity._config.get("default")
    assert supports_device("17100007", 0, entity._config)
    assert not supports_device("17100003", 0, entity._config)
