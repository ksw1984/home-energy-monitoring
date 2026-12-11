import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml
from dotenv import load_dotenv

# ---------------------------------------------------------
# Configuration sources
# ---------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
SOC_PERCENT_MAX = 100.0
NIGHT_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
DEFAULT_NIGHT_SELECTION = {
    "Mon": ("Mon", "Tue", "Wed", "Thu", "Fri"),
    "Tue": ("Tue", "Wed", "Thu", "Fri", "Mon"),
    "Wed": ("Wed", "Thu", "Fri", "Mon", "Tue"),
    "Thu": ("Thu", "Fri", "Mon", "Tue", "Wed"),
    "Fri": ("Fri", "Sat", "Sun"),
    "Sat": ("Sat", "Sun", "Fri"),
    "Sun": ("Sun", "Fri", "Sat"),
}

# Load local secrets and environment variables.
load_dotenv(PROJECT_ROOT / ".env")

CONFIG_FILE = Path(os.getenv("APP_CONFIG_FILE", PROJECT_ROOT / "config.yaml"))


# ---------------------------------------------------------
# Helpers
# ---------------------------------------------------------


def required_secret(name: str) -> str:
    """Read a required secret from the environment.

    Raises:
        RuntimeError: If the secret is missing or empty.
    """
    value = os.getenv(name)

    if not value:
        raise RuntimeError(f"Required secret '{name}' is missing. Please set it in .env or as an environment variable.")

    return value


# ---------------------------------------------------------
# Settings
# ---------------------------------------------------------


@dataclass(frozen=True)
class ComponentConfig:
    type: str
    enabled: bool
    interval: float | None
    attributes: dict[str, Any]
    storage_interval: int | None = None


@dataclass(frozen=True)
class CollectionConfig:
    timezone: str


@dataclass(frozen=True)
class StorageMeasurementConfig:
    source: str
    metric: str
    measurement_type: str = "current"

    @property
    def storage_key(self) -> tuple[str, str, str]:
        return (
            self.source,
            self.metric,
            self.measurement_type,
        )


@dataclass(frozen=True)
class StorageConfig:
    enabled: bool
    measurements: list[StorageMeasurementConfig]


@dataclass(frozen=True)
class EstimatorConfig:
    type: str
    enabled: bool
    lookback: int


@dataclass(frozen=True)
class CalculatorInputConfig:
    """Reference to a measurement used as a formula input.

    `default` is used only when no matching measurement is available in the
    current calculation batch; it is not emitted as a stored measurement.
    """

    source: str
    metric: str
    default: float | None = None


@dataclass(frozen=True)
class CalculationConfig:
    source: str
    metric: str
    unit: str
    formula: str
    inputs: dict[str, CalculatorInputConfig]


@dataclass(frozen=True)
class CalculatorConfig:
    type: str
    enabled: bool
    calculations: list[CalculationConfig]


@dataclass(frozen=True)
class BemsMeasurementRef:
    source: str
    metric: str


@dataclass(frozen=True)
class BemsInputsConfig:
    grid: BemsMeasurementRef
    household: BemsMeasurementRef
    pv: BemsMeasurementRef


@dataclass(frozen=True)
class BemsTariffConfig:
    feed_in_ct_per_kwh: float
    heat_pump_import_ct_per_kwh: float
    household_import_ct_per_kwh: float


@dataclass(frozen=True)
class BemsControlConfig:
    deadband_w: float
    max_output_power_w: float
    # Simulation/replay only: gaps larger than this skip energy integration.
    max_measurement_age_s: float
    # Live only: after this long without a fresh grid sample, request 0 W so
    # the battery neither charges nor feeds in.
    live_max_measurement_age_s: float
    history_alignment_tolerance_s: float
    simulation_ramp_seconds: float
    bems_db_poll_interval_s: float
    hems_mqtt_publish_interval_s: float = 1.0
    # MQTT is the cross-process live feed; database remains for one-shot checks.
    feed: str = "mqtt"
    # Optional CSV log of every setpoint actually sent to an adapter. Works
    # for mock and vendor adapters; set command_log_enabled to false to disable.
    command_log_enabled: bool = False
    command_log_csv: str | None = "data/bems_commands.csv"
    # Heat-pump discharge may only start when the energy above the night
    # reserve covers this many seconds at heat_pump_reference_power_w. Zero
    # disables the gate and keeps the legacy per-cycle reserve cap.
    min_heat_pump_sustain_s: float = 0.0
    heat_pump_reference_power_w: float = 2000.0
    # Recovery charge when SOC falls below (profile.min_soc_percent - threshold).
    # Disabled by default to keep existing behavior unchanged.
    min_soc_recovery_enabled: bool = False
    min_soc_recovery_threshold_percent: float = 2.0
    min_soc_recovery_power_w: float = 600.0
    # Start recovery only after this long without any PV power.
    min_soc_recovery_solar_quiet_s: float = 3600.0


@dataclass(frozen=True)
class BemsNightBaselineEstimationConfig:
    """Configuration for the measured household night baseline.

    `record` stores completed night records. `enabled` uses the measured
    baseline for the reserve calculation; when disabled the fixed baseline is
    used as fallback.
    """

    enabled: bool
    record: bool
    start_at: datetime | None
    min_household_power_w: float
    measurement: str
    safety_factor: float
    max_age_days: int
    min_nights: int
    min_valid_ratio: float
    max_gap_s: float
    min_power_w: float
    max_power_w: float
    household_meter_includes_battery: bool
    selection: dict[str, tuple[str, ...]]


@dataclass(frozen=True)
class BemsNightConfig:
    baseline_household_w: float
    latitude: float
    longitude: float
    timezone: str
    dusk_margin_minutes: int
    dawn_margin_minutes: int
    baseline_estimation: BemsNightBaselineEstimationConfig


@dataclass(frozen=True)
class BatteryProfileConfig:
    name: str
    capacity_wh: float
    min_soc_percent: float
    max_soc_percent: float
    max_charge_power_w: float
    max_discharge_power_w: float
    charge_efficiency: float
    discharge_efficiency: float


@dataclass(frozen=True)
class BemsDeviceConfig:
    id: str
    profile: str
    mode: str
    enabled: bool
    initial_soc_percent: float
    max_output_power_w: float
    attributes: dict[str, Any]


@dataclass(frozen=True)
class BemsConfig:
    enabled: bool
    history_database: str
    inputs: BemsInputsConfig
    tariffs: BemsTariffConfig
    control: BemsControlConfig
    night: BemsNightConfig
    profiles: dict[str, BatteryProfileConfig]
    devices: list[BemsDeviceConfig]


@dataclass(frozen=True)
class Config:
    collection: CollectionConfig
    collectors: list[ComponentConfig]
    databases: list[ComponentConfig]
    estimators: list[EstimatorConfig]
    calculators: list[CalculatorConfig]
    storage: StorageConfig
    bems: BemsConfig | None = None


# ---------------------------------------------------------
# Component configuration
# ---------------------------------------------------------


def _parse_storage_interval(value: Any) -> int | None:
    """Parse the optional persistence cadence without accepting fractions.

    ``storage_interval`` stays an integer number of seconds. An integral YAML
    float such as ``5.0`` is accepted for convenience, but ``5.5`` is rejected
    instead of being silently truncated.

    Args:
        value: Raw YAML value.

    Returns:
        A positive integer, or ``None`` when persistence is not throttled.

    Raises:
        TypeError: If the value is a boolean.
        ValueError: If the value is not a positive whole number.
    """
    if value is None:
        return None

    if isinstance(value, bool):
        raise TypeError(f"storage_interval must be a positive integer, got {value!r}")

    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"storage_interval must be a positive integer, got {value!r}") from exc

    if isinstance(value, float) and not value.is_integer():
        raise ValueError(f"storage_interval must be a whole number, got {value!r}")

    if parsed <= 0:
        raise ValueError(f"storage_interval must be positive, got {value!r}")

    return parsed


def load_component_configs(
    config_data: dict[str, Any],
    key: str,
) -> list[ComponentConfig]:
    return [
        ComponentConfig(
            type=item["type"],
            enabled=item.get("enabled", True),
            interval=(float(item["interval"]) if item.get("interval") is not None else None),
            attributes=item.get("attributes", {}),
            storage_interval=_parse_storage_interval(item.get("storage_interval")),
        )
        for item in config_data[key]
    ]


def load_storage_measurements(
    config_data: dict[str, Any],
) -> list[StorageMeasurementConfig]:
    measurements = []

    for source, measurement_types in config_data.get("storage", {}).get("measurements", {}).items():
        # Allow the simple form:
        #
        # meter_grid:
        #   - grid_import_power
        #
        # which implicitly means measurement_type="current".
        if isinstance(measurement_types, list):
            measurements.extend(
                StorageMeasurementConfig(
                    source=source,
                    metric=metric,
                    measurement_type="current",
                )
                for metric in measurement_types
            )
            continue

        # Allow the explicit form:
        #
        # open_meteo:
        #   current:
        #     - temperature
        #   forecast:
        #     - temperature
        for measurement_type, metrics in measurement_types.items():
            measurements.extend(
                StorageMeasurementConfig(
                    source=source,
                    metric=metric,
                    measurement_type=measurement_type,
                )
                for metric in metrics
            )

    return measurements


def load_estimator_configs(
    config_data: dict[str, Any],
) -> list[EstimatorConfig]:
    configs = []

    for item in config_data.get("estimators", []):
        lookback = int(item.get("lookback", 1))

        if lookback <= 0:
            raise ValueError(f"Estimator lookback must be positive, got {lookback}")

        configs.append(
            EstimatorConfig(
                type=item["type"],
                enabled=item.get("enabled", True),
                lookback=lookback,
            )
        )

    return configs


# ---------------------------------------------------------
# Load configuration
# ---------------------------------------------------------
def load_calculator_configs(
    config_data: dict[str, Any],
) -> list[CalculatorConfig]:
    configs = []

    for item in config_data.get("calculators", []):
        calculations = []

        for calculation in item.get("calculations", []):
            inputs = {
                name: CalculatorInputConfig(
                    source=value["source"],
                    metric=value["metric"],
                    default=(float(value["default"]) if "default" in value else None),
                )
                for name, value in calculation["inputs"].items()
            }

            calculations.append(
                CalculationConfig(
                    source=calculation["source"],
                    metric=calculation["metric"],
                    unit=calculation["unit"],
                    formula=calculation["formula"],
                    inputs=inputs,
                )
            )

        configs.append(
            CalculatorConfig(
                type=item["type"],
                enabled=item.get("enabled", True),
                calculations=calculations,
            )
        )

    return configs


def _load_night_baseline_estimation(  # noqa: C901, PLR0912, PLR0915 - field-specific validation errors stay beside their checks.
    raw: dict[str, Any],
    *,
    timezone_name: str,
) -> BemsNightBaselineEstimationConfig:
    """Parse and validate the measured night-baseline configuration."""
    enabled = raw.get("enabled", False)
    if not isinstance(enabled, bool):
        raise TypeError("BEMS night.baseline_estimation.enabled must be a boolean")

    record = raw.get("record", enabled)
    if not isinstance(record, bool):
        raise TypeError("BEMS night.baseline_estimation.record must be a boolean")

    includes_battery = raw.get("household_meter_includes_battery", True)
    if not isinstance(includes_battery, bool):
        raise TypeError("BEMS night.baseline_estimation.household_meter_includes_battery must be a boolean")

    raw_selection = raw.get("selection", DEFAULT_NIGHT_SELECTION)
    if not isinstance(raw_selection, dict):
        raise TypeError("BEMS night.baseline_estimation.selection must be a mapping")
    unknown_weekdays = set(raw_selection) - set(NIGHT_WEEKDAYS)
    missing_weekdays = set(NIGHT_WEEKDAYS) - set(raw_selection)
    if unknown_weekdays or missing_weekdays:
        raise ValueError("BEMS night.baseline_estimation.selection must contain exactly Mon..Sun")
    selection: dict[str, tuple[str, ...]] = {}
    for key, values in raw_selection.items():
        if not isinstance(values, (list, tuple)) or not values:
            raise TypeError(f"BEMS night.baseline_estimation.selection.{key} must be a non-empty list")
        invalid = [value for value in values if value not in NIGHT_WEEKDAYS]
        if invalid:
            raise ValueError(f"BEMS night.baseline_estimation.selection.{key} contains unknown weekdays: {invalid}")
        selection[key] = tuple(values)

    raw_start_at = raw.get("start_at")
    start_at: datetime | None = None
    if raw_start_at is not None:
        if not isinstance(raw_start_at, str) or not raw_start_at.strip():
            raise ValueError("BEMS night.baseline_estimation.start_at must be a non-empty datetime string")
        try:
            start_at = datetime.fromisoformat(raw_start_at.strip())
        except ValueError as exc:
            raise ValueError("BEMS night.baseline_estimation.start_at must be an ISO datetime like '2026-11-16 15:00'") from exc
        start_at = start_at.replace(tzinfo=ZoneInfo(timezone_name)) if start_at.tzinfo is None else start_at.astimezone(ZoneInfo(timezone_name))

    config = BemsNightBaselineEstimationConfig(
        enabled=enabled,
        record=record,
        start_at=start_at,
        min_household_power_w=float(raw.get("min_household_power_w", 50.0)),
        measurement=str(raw.get("measurement", "bems_night_household")),
        safety_factor=float(raw.get("safety_factor", 1.15)),
        max_age_days=int(raw.get("max_age_days", 28)),
        min_nights=int(raw.get("min_nights", 2)),
        min_valid_ratio=float(raw.get("min_valid_ratio", 0.9)),
        max_gap_s=float(raw.get("max_gap_s", 120.0)),
        min_power_w=float(raw.get("min_power_w", 100.0)),
        max_power_w=float(raw.get("max_power_w", 2000.0)),
        household_meter_includes_battery=includes_battery,
        selection=selection,
    )
    if config.start_at is None and (config.record or config.enabled):
        raise ValueError("BEMS night.baseline_estimation.start_at is required when record or enabled is true")
    if not config.measurement:
        raise ValueError("BEMS night.baseline_estimation.measurement must not be empty")
    if config.safety_factor <= 0:
        raise ValueError("BEMS night.baseline_estimation.safety_factor must be positive")
    if config.max_age_days <= 0:
        raise ValueError("BEMS night.baseline_estimation.max_age_days must be positive")
    if config.min_nights <= 0:
        raise ValueError("BEMS night.baseline_estimation.min_nights must be positive")
    if not 0 < config.min_valid_ratio <= 1:
        raise ValueError("BEMS night.baseline_estimation.min_valid_ratio must be in (0, 1]")
    if config.max_gap_s <= 0:
        raise ValueError("BEMS night.baseline_estimation.max_gap_s must be positive")
    if config.min_household_power_w < 0:
        raise ValueError("BEMS night.baseline_estimation.min_household_power_w cannot be negative")
    if not 0 <= config.min_power_w < config.max_power_w:
        raise ValueError("BEMS night.baseline_estimation power limits must satisfy 0 <= min < max")
    return config


def _load_bems_config(config_data: dict[str, Any]) -> BemsConfig:  # noqa: C901, PLR0912, PLR0915 - field-specific validation errors stay beside their checks.
    raw = config_data.get("bems", {})
    raw_inputs = raw.get("inputs", {})
    raw_control = raw.get("control", {})
    raw_tariffs = raw.get("tariffs", {})
    raw_night = raw.get("night", {})
    raw_baseline_estimation = raw_night.get("baseline_estimation", {})

    def measurement_ref(name: str, default_source: str, default_metric: str) -> BemsMeasurementRef:
        item = raw_inputs.get(name, {})
        return BemsMeasurementRef(
            source=str(item.get("source", default_source)),
            metric=str(item.get("metric", default_metric)),
        )

    profiles: dict[str, BatteryProfileConfig] = {}
    for profile_id, item in raw.get("profiles", {}).items():
        profile = BatteryProfileConfig(
            name=str(item.get("name", profile_id)),
            capacity_wh=float(item["capacity_wh"]),
            min_soc_percent=float(item.get("min_soc_percent", 10.0)),
            max_soc_percent=float(item.get("max_soc_percent", 100.0)),
            max_charge_power_w=float(item["max_charge_power_w"]),
            max_discharge_power_w=float(item["max_discharge_power_w"]),
            charge_efficiency=float(item["charge_efficiency"]),
            discharge_efficiency=float(item["discharge_efficiency"]),
        )
        if profile.capacity_wh <= 0:
            raise ValueError(f"BEMS profile '{profile_id}' capacity_wh must be positive")
        if not 0 <= profile.min_soc_percent < profile.max_soc_percent <= SOC_PERCENT_MAX:
            raise ValueError(f"BEMS profile '{profile_id}' SOC limits must satisfy 0 <= min < max <= 100")
        if profile.max_charge_power_w <= 0 or profile.max_discharge_power_w <= 0:
            raise ValueError(f"BEMS profile '{profile_id}' charge and discharge limits must be positive")
        if not 0 < profile.charge_efficiency <= 1 or not 0 < profile.discharge_efficiency <= 1:
            raise ValueError(f"BEMS profile '{profile_id}' efficiencies must be in (0, 1]")
        profiles[profile_id] = profile

    devices = [
        BemsDeviceConfig(
            id=str(item["id"]),
            profile=str(item["profile"]),
            mode=str(item.get("mode", "simulation")),
            enabled=bool(item.get("enabled", True)),
            initial_soc_percent=float(item.get("initial_soc_percent", 50.0)),
            max_output_power_w=float(item.get("max_output_power_w", 800.0)),
            attributes=item.get("attributes", {}),
        )
        for item in raw.get("devices", [])
    ]
    device_ids = [device.id for device in devices]
    if len(device_ids) != len(set(device_ids)):
        raise ValueError("BEMS device IDs must be unique")
    for device in devices:
        if device.profile not in profiles:
            raise ValueError(f"BEMS device '{device.id}' references unknown profile '{device.profile}'")
        if device.mode not in {"simulation", "live"}:
            raise ValueError(f"BEMS device '{device.id}' mode must be 'simulation' or 'live'")
        if "mock" in device.attributes and not isinstance(device.attributes["mock"], bool):
            raise ValueError(f"BEMS device '{device.id}' attributes.mock must be a boolean")
        if device.attributes.get("mock") is True and device.mode != "live":
            raise ValueError(f"BEMS device '{device.id}' attributes.mock requires mode: live")
        if not 0 <= device.initial_soc_percent <= SOC_PERCENT_MAX:
            raise ValueError(f"BEMS device '{device.id}' initial_soc_percent must be between 0 and 100")
        profile = profiles[device.profile]
        if not profile.min_soc_percent <= device.initial_soc_percent <= profile.max_soc_percent:
            raise ValueError(f"BEMS device '{device.id}' initial SOC must be within its profile's SOC limits")
        if device.max_output_power_w < 0:
            raise ValueError(f"BEMS device '{device.id}' max_output_power_w cannot be negative")

    feed = str(raw_control.get("feed", "mqtt"))

    if feed not in {"mqtt", "bus", "database"}:
        raise ValueError("BEMS control.feed must be 'mqtt', 'bus' or 'database'")

    command_log_enabled = raw_control.get("command_log_enabled", False)
    command_log_csv = raw_control.get("command_log_csv", "data/bems_commands.csv")

    if not isinstance(command_log_enabled, bool):
        raise TypeError("BEMS control.command_log_enabled must be a boolean")
    if command_log_csv is not None and (not isinstance(command_log_csv, str) or not command_log_csv.strip()):
        raise ValueError("BEMS control.command_log_csv must be a non-empty path or null")

    min_soc_recovery_enabled = raw_control.get("min_soc_recovery_enabled", False)
    if not isinstance(min_soc_recovery_enabled, bool):
        raise TypeError("BEMS control.min_soc_recovery_enabled must be a boolean")

    control = BemsControlConfig(
        deadband_w=float(raw_control.get("deadband_w", 20.0)),
        max_output_power_w=float(raw_control.get("max_output_power_w", 800.0)),
        max_measurement_age_s=float(raw_control.get("max_measurement_age_s", 20.0)),
        live_max_measurement_age_s=float(raw_control.get("live_max_measurement_age_s", 3.0)),
        history_alignment_tolerance_s=float(raw_control.get("history_alignment_tolerance_s", 10.0)),
        simulation_ramp_seconds=float(raw_control.get("simulation_ramp_seconds", 10.0)),
        bems_db_poll_interval_s=float(raw_control.get("bems_db_poll_interval_s", 5.0)),
        hems_mqtt_publish_interval_s=float(raw_control.get("hems_mqtt_publish_interval_s", 1.0)),
        feed=feed,
        command_log_enabled=command_log_enabled,
        command_log_csv=command_log_csv,
        min_heat_pump_sustain_s=float(raw_control.get("min_heat_pump_sustain_s", 0.0)),
        heat_pump_reference_power_w=float(raw_control.get("heat_pump_reference_power_w", 2000.0)),
        min_soc_recovery_enabled=min_soc_recovery_enabled,
        min_soc_recovery_threshold_percent=float(raw_control.get("min_soc_recovery_threshold_percent", 2.0)),
        min_soc_recovery_power_w=float(raw_control.get("min_soc_recovery_power_w", 600.0)),
        min_soc_recovery_solar_quiet_s=float(raw_control.get("min_soc_recovery_solar_quiet_s", 3600.0)),
    )
    if control.deadband_w < 0 or control.max_output_power_w < 0:
        raise ValueError("BEMS deadband and output power limit cannot be negative")
    if min(control.max_measurement_age_s, control.history_alignment_tolerance_s, control.simulation_ramp_seconds) < 0:
        raise ValueError("BEMS time settings cannot be negative")
    if control.live_max_measurement_age_s <= 0:
        raise ValueError("BEMS live_max_measurement_age_s must be positive")
    if control.bems_db_poll_interval_s <= 0:
        raise ValueError("BEMS bems_db_poll_interval_s must be positive")
    if control.hems_mqtt_publish_interval_s <= 0:
        raise ValueError("BEMS hems_mqtt_publish_interval_s must be positive")
    if control.min_heat_pump_sustain_s < 0 or control.heat_pump_reference_power_w < 0:
        raise ValueError("BEMS heat-pump sustain time and reference power cannot be negative")
    if control.min_soc_recovery_threshold_percent < 0:
        raise ValueError("BEMS min_soc_recovery_threshold_percent cannot be negative")
    if control.min_soc_recovery_power_w <= 0:
        raise ValueError("BEMS min_soc_recovery_power_w must be positive")
    if control.min_soc_recovery_solar_quiet_s < 0:
        raise ValueError("BEMS min_soc_recovery_solar_quiet_s cannot be negative")
    if min_soc_recovery_enabled:
        for profile_id, profile in profiles.items():
            trigger_soc = profile.min_soc_percent - control.min_soc_recovery_threshold_percent
            if trigger_soc < 0:
                raise ValueError(f"BEMS min_soc_recovery_threshold_percent makes trigger SOC negative for profile '{profile_id}'")

    night_timezone = str(raw_night.get("timezone", config_data.get("collection", {}).get("timezone", "Europe/Berlin")))
    night = BemsNightConfig(
        baseline_household_w=float(raw_night.get("baseline_household_w", 250.0)),
        latitude=float(raw_night.get("latitude", 52.4)),
        longitude=float(raw_night.get("longitude", 13.7)),
        timezone=night_timezone,
        dusk_margin_minutes=int(raw_night.get("dusk_margin_minutes", 30)),
        dawn_margin_minutes=int(raw_night.get("dawn_margin_minutes", 30)),
        baseline_estimation=_load_night_baseline_estimation(raw_baseline_estimation, timezone_name=night_timezone),
    )
    if night.baseline_household_w < 0 or min(night.dusk_margin_minutes, night.dawn_margin_minutes) < 0:
        raise ValueError("BEMS night baseline and margins cannot be negative")

    database_types = [item["type"] for item in config_data.get("databases", [])]
    default_history_database = "influxdb" if "influxdb" in database_types else (database_types[0] if database_types else "")
    history_database = str(raw.get("history_database", default_history_database))
    if raw and history_database not in database_types:
        raise ValueError(f"BEMS history_database '{history_database}' is not configured under databases")

    return BemsConfig(
        enabled=bool(raw.get("enabled", bool(raw))),
        history_database=history_database,
        inputs=BemsInputsConfig(
            grid=measurement_ref("grid", "meter_grid_dlms", "grid_active_power"),
            household=measurement_ref("household", "meter_household_dlms", "grid_active_power"),
            pv=measurement_ref("pv", "inverter_fronius", "pv_power"),
        ),
        tariffs=BemsTariffConfig(
            feed_in_ct_per_kwh=float(raw_tariffs.get("feed_in_ct_per_kwh", 7.8)),
            heat_pump_import_ct_per_kwh=float(raw_tariffs.get("heat_pump_import_ct_per_kwh", 22.0)),
            household_import_ct_per_kwh=float(raw_tariffs.get("household_import_ct_per_kwh", 30.0)),
        ),
        control=control,
        night=night,
        profiles=profiles,
        devices=devices,
    )


def load_config() -> Config:
    with CONFIG_FILE.open(encoding="utf-8") as file:
        config_data = yaml.safe_load(file)

    return Config(
        collection=CollectionConfig(timezone=config_data.get("collection", {}).get("timezone", "Europe/Berlin")),
        # collectors and databases
        collectors=load_component_configs({**config_data, "collectors": config_data.get("collectors", [])}, "collectors"),
        databases=load_component_configs({**config_data, "databases": config_data.get("databases", [])}, "databases"),
        # estimator and calculator
        estimators=load_estimator_configs(config_data),
        calculators=load_calculator_configs(config_data),
        # storage
        storage=StorageConfig(
            enabled=config_data.get("storage", {}).get("enabled", False),
            measurements=load_storage_measurements(config_data),
        ),
        bems=_load_bems_config(config_data),
    )


config_obj = load_config()
