import asyncio
import contextlib
import csv
from dataclasses import replace
from datetime import datetime, timedelta, timezone, UTC
from unittest.mock import patch

from src.bems.core.domain import BatteryIdentity, BatteryPowerCommand, BatteryState
from src.bems.services.live import LiveControlService
from src.config.config import config_obj
from src.databases.base_database import BaseDatabase
from src.shared.measurement import Measurement
from src.shared.measurement_bus import MeasurementBus

import pytest


class MemoryDatabase(BaseDatabase):
    """In-memory query/store backend for live-service tests."""

    def __init__(self, measurements: list[Measurement] | None = None) -> None:
        super().__init__(type="memory", enabled=True)
        self.measurements = measurements or []
        self.writes: list[Measurement] = []

    async def store(self, measurements: list[Measurement]) -> None:
        self.writes.extend(measurements)

    async def query_measurements(  # noqa: PLR0913 - implements the shared database query contract.
        self,
        *,
        source: str,
        metrics: list[str],
        start: datetime | None = None,
        stop: datetime | None = None,
        after: datetime | None = None,
        limit: int = 1000,
    ) -> list[Measurement]:
        return sorted(
            [
                point
                for point in self.measurements
                if point.source == source
                and point.metric in metrics
                and (start is None or point.timestamp >= start)
                and (stop is None or point.timestamp < stop)
                and (after is None or point.timestamp > after)
            ],
            key=lambda point: point.timestamp,
        )[:limit]


class RecordingBattery:
    """Record targets and expose them as immediately observed mock power."""

    def __init__(self, *, fail_reads: bool = False) -> None:
        self.targets: list[BatteryPowerCommand] = []
        self.timestamp = datetime(2026, 10, 18, tzinfo=UTC)
        self.power_w = 0.0
        self.fail_reads = fail_reads
        self.fail_identity = False
        self.fail_sets = False
        self.command_refresh_interval_s: float | None = None
        self.configured_discharge_limit_w: float | None = None

    async def get_state(self) -> BatteryState:
        if self.fail_reads:
            raise ConnectionError("mock read failed")
        return BatteryState(self.timestamp, 50, 3500, max(0, self.power_w), max(0, -self.power_w))

    async def get_identity(self) -> BatteryIdentity:
        if self.fail_identity:
            raise ConnectionError("mock identity read failed")
        return BatteryIdentity("A17E2", "1.0.0")

    async def configure_device_limits(self, *, discharge_limit_w: float) -> None:
        self.configured_discharge_limit_w = discharge_limit_w

    async def set_power(self, command: BatteryPowerCommand) -> None:
        if self.fail_sets:
            raise ConnectionError("mock write failed")
        self.targets.append(command)
        self.timestamp = command.timestamp
        self.power_w = command.power_w


class FakeNightBaseline:
    """Return a known measured baseline and record provider interactions."""

    def __init__(self, power_w: float | None) -> None:
        self.power_w = power_w
        self.refresh_calls = 0
        self.power_calls: list[datetime] = []

    async def refresh_completed_night(self, now: datetime) -> None:
        del now
        self.refresh_calls += 1

    async def power_for(self, timestamp: datetime) -> float | None:
        self.power_calls.append(timestamp)
        return self.power_w


def live_config():
    """Use the repository's default BEMS settings with one enabled live device."""
    assert config_obj.bems is not None
    device = replace(
        config_obj.bems.devices[0],
        id="test_live",
        mode="live",
        attributes={"expected_model": "A17E2", "supported_firmware_versions": ["1.0.0"]},
    )
    return replace(config_obj.bems, devices=[device])


def input_measurements(timestamp: datetime) -> list[Measurement]:
    """Create a fresh cascade sample using the configured source names."""
    bems = config_obj.bems
    assert bems is not None
    return [
        Measurement(timestamp, bems.inputs.grid.source, bems.inputs.grid.metric, 500, "W"),
        Measurement(timestamp, bems.inputs.household.source, bems.inputs.household.metric, 300, "W"),
        Measurement(timestamp, bems.inputs.pv.source, bems.inputs.pv.metric, 200, "W"),
    ]


def test_live_service_processes_new_meter_rows_once_and_persists_observed_state():
    timestamp = datetime(2026, 10, 18, 12, tzinfo=UTC)
    now = timestamp + timedelta(seconds=2)
    input_database = MemoryDatabase(input_measurements(timestamp))
    output_database = MemoryDatabase()
    battery = RecordingBattery()
    service = LiveControlService(
        config=live_config(),
        input_database=input_database,
        output_databases=[output_database],
        batteries={"test_live": battery},
    )

    assert asyncio.run(service.run_once(now=now)) == 1
    assert asyncio.run(service.run_once(now=now)) == 0
    assert len(battery.targets) == 1
    assert battery.targets[0].power_w == -300
    metrics = {point.metric for point in output_database.writes}
    assert {
        "battery_requested_power",
        "battery_actual_power",
        "battery_soc",
        "battery_energy_stored",
        "battery_night_reserve_kwh",
    } <= metrics
    assert "battery_available" not in metrics
    assert "firmware_compatible" not in metrics


def test_state_measurements_use_sample_timezone_offset():
    """Keep adapter UTC readings in the sample's CET representation."""
    sample_time = datetime(
        2026,
        11,
        25,
        7,
        13,
        57,
        tzinfo=timezone(timedelta(hours=1)),
    )
    state = BatteryState(
        timestamp=datetime(2026, 11, 25, 6, 13, 57, tzinfo=UTC),
        soc_percent=42.0,
        energy_wh=3400.0,
        charge_power_w=0.0,
        discharge_power_w=290.0,
    )

    measurements = LiveControlService._state_measurements(
        live_config().devices[0],
        sample_time,
        0.0,
        state,
        control_ok=1,
        stale=0,
    )

    assert {point.timestamp.utcoffset() for point in measurements} == {timedelta(hours=1)}
    assert all(point.timestamp == sample_time for point in measurements)


def test_live_service_uses_measured_baseline_and_persists_it():
    timestamp = datetime(2026, 10, 18, 12, tzinfo=UTC)
    output_database = MemoryDatabase()
    battery = RecordingBattery()
    provider = FakeNightBaseline(420.0)
    service = LiveControlService(
        config=live_config(),
        input_database=MemoryDatabase(input_measurements(timestamp)),
        output_databases=[output_database],
        batteries={"test_live": battery},
        night_baseline=provider,
    )

    assert asyncio.run(service.run_once(now=timestamp + timedelta(seconds=2))) == 1
    assert provider.refresh_calls == 1
    assert provider.power_calls == [timestamp]
    baseline_writes = [point for point in output_database.writes if point.metric == "night_baseline_power"]
    assert len(baseline_writes) == 1
    assert baseline_writes[0].value == 0.42
    assert baseline_writes[0].unit == "kW"
    assert any(point.metric == "battery_night_reserve_kwh" for point in output_database.writes)


def test_live_service_uses_fixed_baseline_when_provider_has_no_value():
    timestamp = datetime(2026, 10, 18, 12, tzinfo=UTC)
    output_database = MemoryDatabase()
    battery = RecordingBattery()
    provider = FakeNightBaseline(None)
    service = LiveControlService(
        config=live_config(),
        input_database=MemoryDatabase(input_measurements(timestamp)),
        output_databases=[output_database],
        batteries={"test_live": battery},
        night_baseline=provider,
    )

    assert asyncio.run(service.run_once(now=timestamp + timedelta(seconds=2))) == 1
    baseline_writes = [point for point in output_database.writes if point.metric == "night_baseline_power"]
    assert baseline_writes[0].value == config_obj.bems.night.baseline_household_w / 1000.0
    assert baseline_writes[0].unit == "kW"


def test_live_service_logs_accepted_commands_to_csv(tmp_path):
    timestamp = datetime(2026, 10, 18, 12, tzinfo=UTC)
    battery = RecordingBattery()
    path = tmp_path / "commands.csv"
    service = LiveControlService(
        config=replace(live_config(), control=replace(live_config().control, command_log_enabled=True)),
        input_database=MemoryDatabase(input_measurements(timestamp)),
        output_databases=[],
        batteries={"test_live": battery},
        command_log_csv=path,
    )

    assert asyncio.run(service.run_once(now=timestamp + timedelta(seconds=2))) == 1

    with path.open(newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))

    assert len(rows) == 1
    assert rows[0]["device_id"] == "test_live"
    assert float(rows[0]["requested_power_w"]) == -300.0
    assert float(rows[0]["accepted_power_w"]) == -300.0
    assert float(rows[0]["soc_percent"]) == 50.0
    assert rows[0]["status"] == "accepted"
    assert rows[0]["error"] == ""


def test_live_service_logs_failed_commands_without_accepted_power(tmp_path):
    timestamp = datetime(2026, 10, 18, 12, tzinfo=UTC)
    battery = RecordingBattery()
    battery.fail_sets = True
    path = tmp_path / "commands.csv"
    service = LiveControlService(
        config=replace(live_config(), control=replace(live_config().control, command_log_enabled=True)),
        input_database=MemoryDatabase(input_measurements(timestamp)),
        output_databases=[],
        batteries={"test_live": battery},
        command_log_csv=path,
    )

    assert asyncio.run(service.run_once(now=timestamp + timedelta(seconds=2))) == 1

    with path.open(newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))

    assert len(rows) == 1
    assert float(rows[0]["requested_power_w"]) == -300.0
    assert rows[0]["accepted_power_w"] == ""
    assert rows[0]["soc_percent"] == ""
    assert rows[0]["status"] == "failed"
    assert "mock write failed" in rows[0]["error"]


def test_stale_failsafe_logs_zero_command(tmp_path):
    timestamp = datetime(2026, 10, 18, 12, tzinfo=UTC)
    battery = RecordingBattery()
    path = tmp_path / "commands.csv"
    service = LiveControlService(
        config=replace(live_config(), control=replace(live_config().control, command_log_enabled=True)),
        input_database=MemoryDatabase(),
        output_databases=[],
        batteries={"test_live": battery},
        command_log_csv=path,
    )

    assert asyncio.run(service.run_once(now=timestamp)) == 0

    with path.open(newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))

    assert len(rows) == 1
    assert float(rows[0]["requested_power_w"]) == 0.0
    assert float(rows[0]["accepted_power_w"]) == 0.0
    assert float(rows[0]["soc_percent"]) == 50.0
    assert rows[0]["status"] == "accepted"


def test_live_controller_reconstructs_load_before_existing_battery_output():
    timestamp = datetime(2026, 10, 18, 12, tzinfo=UTC)
    bems = config_obj.bems
    assert bems is not None
    points = [
        Measurement(timestamp, bems.inputs.grid.source, bems.inputs.grid.metric, 500, "W"),
        Measurement(timestamp, bems.inputs.household.source, bems.inputs.household.metric, 500, "W"),
        Measurement(timestamp, bems.inputs.pv.source, bems.inputs.pv.metric, 0, "W"),
    ]
    battery = RecordingBattery()
    service = LiveControlService(
        config=live_config(),
        input_database=MemoryDatabase(points),
        output_databases=[],
        batteries={"test_live": battery},
    )
    asyncio.run(service.run_once(now=timestamp + timedelta(seconds=1)))
    assert battery.targets[-1].power_w == -480

    # The next meter point reflects the prior 480 W discharge and sits at the
    # 20 W deadband. Actual delivery reconstructs the original 500 W demand.
    second_timestamp = timestamp + timedelta(seconds=5)
    points.extend(
        [
            Measurement(second_timestamp, points[0].source, points[0].metric, 20, "W"),
            Measurement(second_timestamp, points[1].source, points[1].metric, 20, "W"),
            Measurement(second_timestamp, points[2].source, points[2].metric, 0, "W"),
        ]
    )
    asyncio.run(service.run_once(now=second_timestamp + timedelta(seconds=1)))
    assert battery.targets[-1].power_w == -480


def test_live_service_blocks_unapproved_firmware_and_records_compatibility():
    timestamp = datetime(2026, 10, 18, 12, tzinfo=UTC)
    output_database = MemoryDatabase()
    battery = RecordingBattery()
    settings = live_config()
    device = replace(
        settings.devices[0],
        attributes={
            "expected_model": "A17E2",
            "supported_firmware_versions": ["1.0.1"],
        },
    )
    service = LiveControlService(
        config=replace(settings, devices=[device]),
        input_database=MemoryDatabase(input_measurements(timestamp)),
        output_databases=[output_database],
        batteries={"test_live": battery},
    )

    assert asyncio.run(service.run_once(now=timestamp + timedelta(seconds=1))) == 1

    assert battery.targets == []
    assert not any(point.metric == "battery_device_alive" for point in output_database.writes)
    assert not any(point.metric == "firmware_compatible" for point in output_database.writes)
    assert any(point.metric == "battery_control_ok" and point.value == 0 for point in output_database.writes)


def test_live_service_blocks_when_firmware_allowlist_is_missing():
    timestamp = datetime(2026, 10, 18, 12, tzinfo=UTC)
    battery = RecordingBattery()
    settings = live_config()
    device = replace(settings.devices[0], attributes={"expected_model": "A17E2"})
    service = LiveControlService(
        config=replace(settings, devices=[device]),
        input_database=MemoryDatabase(input_measurements(timestamp)),
        output_databases=[],
        batteries={"test_live": battery},
    )

    asyncio.run(service.run_once(now=timestamp + timedelta(seconds=1)))

    assert battery.targets == []


def test_live_service_blocks_control_when_device_identity_is_unavailable():
    timestamp = datetime(2026, 10, 18, 12, tzinfo=UTC)
    output_database = MemoryDatabase()
    battery = RecordingBattery()
    battery.fail_identity = True
    service = LiveControlService(
        config=live_config(),
        input_database=MemoryDatabase(input_measurements(timestamp)),
        output_databases=[output_database],
        batteries={"test_live": battery},
    )

    asyncio.run(service.run_once(now=timestamp + timedelta(seconds=1)))

    assert battery.targets == []
    assert any(point.metric == "battery_control_ok" and point.value == 0 for point in output_database.writes)


def test_live_service_requests_zero_when_inputs_become_stale():
    timestamp = datetime(2026, 10, 18, 12, tzinfo=UTC)
    input_database = MemoryDatabase(input_measurements(timestamp))
    output_database = MemoryDatabase()
    battery = RecordingBattery()
    service = LiveControlService(
        config=live_config(),
        input_database=input_database,
        output_databases=[output_database],
        batteries={"test_live": battery},
    )

    asyncio.run(service.run_once(now=timestamp + timedelta(seconds=1)))
    asyncio.run(service.run_once(now=timestamp + timedelta(seconds=25)))

    assert [command.power_w for command in battery.targets] == [-300.0, 0]
    assert any(point.metric == "battery_stale_input" and point.value == 1 for point in output_database.writes)


def test_adapter_failure_is_recorded_and_does_not_raise_from_poll_cycle():
    timestamp = datetime(2026, 10, 18, 12, tzinfo=UTC)
    output_database = MemoryDatabase()
    service = LiveControlService(
        config=live_config(),
        input_database=MemoryDatabase(input_measurements(timestamp)),
        output_databases=[output_database],
        batteries={"test_live": RecordingBattery(fail_reads=True)},
    )

    assert asyncio.run(service.run_once(now=timestamp + timedelta(seconds=1))) == 1
    assert any(point.metric == "battery_control_ok" and point.value == 0 for point in output_database.writes)


def test_invalid_meter_unit_triggers_zero_power_failsafe():
    timestamp = datetime(2026, 10, 18, 12, tzinfo=UTC)
    data = input_measurements(timestamp)
    data[0] = replace(data[0], unit="MW")
    battery = RecordingBattery()
    service = LiveControlService(
        config=live_config(),
        input_database=MemoryDatabase(data),
        output_databases=[MemoryDatabase()],
        batteries={"test_live": battery},
    )

    assert asyncio.run(service.run_once(now=timestamp + timedelta(seconds=1))) == 0
    assert battery.targets and battery.targets[-1].power_w == 0


def test_stale_failsafe_retries_if_first_zero_command_fails():
    battery = RecordingBattery()
    battery.fail_sets = True
    service = LiveControlService(
        config=live_config(),
        input_database=MemoryDatabase(),
        output_databases=[MemoryDatabase()],
        batteries={"test_live": battery},
    )
    now = datetime(2026, 10, 18, 12, tzinfo=UTC)

    asyncio.run(service.run_once(now=now))
    battery.fail_sets = False
    asyncio.run(service.run_once(now=now + timedelta(seconds=5)))

    assert [command.power_w for command in battery.targets] == [0]


def test_stale_failsafe_sends_zero_even_when_firmware_is_unverified():
    timestamp = datetime(2026, 10, 18, 12, tzinfo=UTC)
    config = live_config()
    device = replace(
        config.devices[0],
        attributes={"expected_model": "OTHER", "supported_firmware_versions": ["9.9.9"]},
    )
    battery = RecordingBattery()
    output_database = MemoryDatabase()
    service = LiveControlService(
        config=replace(config, devices=[device]),
        input_database=MemoryDatabase(),
        output_databases=[output_database],
        batteries={"test_live": battery},
    )

    asyncio.run(service.run_once(now=timestamp))

    assert [command.power_w for command in battery.targets] == [0.0]
    assert not any(point.metric == "firmware_compatible" for point in output_database.writes)
    assert not any(point.metric == "battery_control_ok" for point in output_database.writes)


def test_live_service_logs_recovery_after_device_read_failure(caplog):
    timestamp = datetime(2026, 10, 18, 12, tzinfo=UTC)
    input_database = MemoryDatabase(input_measurements(timestamp))
    battery = RecordingBattery()
    service = LiveControlService(
        config=live_config(),
        input_database=input_database,
        output_databases=[],
        batteries={"test_live": battery},
    )

    async def _fail_get_state() -> BatteryState:
        raise RuntimeError("report timeout")

    original = battery.get_state
    battery.get_state = _fail_get_state  # type: ignore[method-assign]
    asyncio.run(service.run_once(now=timestamp))

    battery.get_state = original  # type: ignore[method-assign]
    next_timestamp = timestamp + timedelta(seconds=1)
    input_database.measurements.extend(input_measurements(next_timestamp))
    with caplog.at_level("INFO"):
        asyncio.run(service.run_once(now=next_timestamp))

    assert any("recovered" in record.message.lower() for record in caplog.records)


def test_live_service_requires_adapters_only_for_enabled_live_devices():
    with pytest.raises(ValueError, match="Missing battery adapters"):
        LiveControlService(
            config=live_config(),
            input_database=MemoryDatabase(),
            output_databases=[],
            batteries={},
        )


def test_live_service_refreshes_time_limited_vendor_setpoints():
    """A vendor adapter can renew an unchanged command before it expires."""
    timestamp = datetime(2026, 10, 18, 12, tzinfo=UTC)
    input_database = MemoryDatabase(input_measurements(timestamp))
    battery = RecordingBattery()
    battery.command_refresh_interval_s = 20
    service = LiveControlService(
        config=live_config(),
        input_database=input_database,
        output_databases=[],
        batteries={"test_live": battery},
    )

    assert asyncio.run(service.run_once(now=timestamp + timedelta(seconds=2))) == 1
    assert len(battery.targets) == 1

    next_timestamp = timestamp + timedelta(seconds=22)
    next_points = input_measurements(next_timestamp)
    # Keep the same underlying load after accounting for the previously
    # delivered -300 W battery output.
    next_points[0] = replace(next_points[0], value=200)
    next_points[1] = replace(next_points[1], value=0)
    input_database.measurements.extend(next_points)
    assert asyncio.run(service.run_once(now=next_timestamp + timedelta(seconds=1))) == 1
    assert len(battery.targets) == 2
    assert battery.targets[0].power_w == battery.targets[1].power_w


# ---------------------------------------------------------
# Bus-fed live control (HEMS-hosted)
# ---------------------------------------------------------


async def wait_until(predicate, *, timeout: float = 1.0) -> None:
    """Poll a cheap predicate until it is true or the timeout expires."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout

    while not predicate():
        if loop.time() >= deadline:
            raise AssertionError("condition not met before timeout")

        await asyncio.sleep(0.005)


async def cancel_and_wait(task: asyncio.Task[None]) -> None:
    """Cancel a background service and wait for its cleanup to finish."""
    task.cancel()

    with contextlib.suppress(asyncio.CancelledError):
        await task


def test_bus_mode_controls_once_per_grid_timestamp():
    timestamp = datetime.now(UTC)

    async def scenario() -> None:
        bus = MeasurementBus()
        battery = RecordingBattery()
        service = LiveControlService(
            config=live_config(),
            output_databases=[],
            batteries={"test_live": battery},
            bus=bus,
        )

        bus.publish(input_measurements(timestamp))
        task = asyncio.create_task(service.run_forever_bus())

        try:
            await wait_until(lambda: len(battery.targets) == 1)
            assert battery.targets[0].power_w == -300

            # Republishing the same timestamp must not trigger another cycle.
            bus.publish(input_measurements(timestamp))
            await asyncio.sleep(0.02)
            assert len(battery.targets) == 1
        finally:
            await cancel_and_wait(task)

    # Keep the heat pump blocked so this test only checks bus deduplication.
    with patch("src.bems.services.live.night_reserve_wh", return_value=5000.0):
        asyncio.run(scenario())


def test_bus_mode_controls_on_each_new_grid_sample():
    first = datetime.now(UTC)

    async def scenario() -> None:
        bus = MeasurementBus()
        battery = RecordingBattery()
        service = LiveControlService(
            config=live_config(),
            output_databases=[],
            batteries={"test_live": battery},
            bus=bus,
        )

        bus.publish(input_measurements(first))
        task = asyncio.create_task(service.run_forever_bus())

        try:
            await wait_until(lambda: len(battery.targets) == 1)

            second = datetime.now(UTC)
            bus.publish(input_measurements(second))

            await wait_until(lambda: len(battery.targets) == 2)
            assert battery.targets[1].timestamp == second
        finally:
            await cancel_and_wait(task)

    asyncio.run(scenario())


def test_bus_mode_accepts_household_sample_slightly_newer_than_grid():
    """A household timestamp a few ms after the grid must not trigger 0 W."""
    bems = config_obj.bems
    assert bems is not None
    timestamp = datetime.now(UTC)

    async def scenario() -> None:
        bus = MeasurementBus()
        battery = RecordingBattery()
        service = LiveControlService(
            config=live_config(),
            output_databases=[],
            batteries={"test_live": battery},
            bus=bus,
        )

        bus.publish(
            [
                Measurement(
                    timestamp,
                    bems.inputs.grid.source,
                    bems.inputs.grid.metric,
                    500.0,
                    "W",
                ),
                Measurement(
                    timestamp + timedelta(milliseconds=5),
                    bems.inputs.household.source,
                    bems.inputs.household.metric,
                    300.0,
                    "W",
                ),
                Measurement(
                    timestamp,
                    bems.inputs.pv.source,
                    bems.inputs.pv.metric,
                    200.0,
                    "W",
                ),
            ]
        )
        task = asyncio.create_task(service.run_forever_bus())

        try:
            await wait_until(lambda: len(battery.targets) == 1)
            assert battery.targets[0].power_w == -300
        finally:
            await cancel_and_wait(task)

    # Keep the heat pump blocked so only the alignment path is exercised.
    with patch("src.bems.services.live.night_reserve_wh", return_value=5000.0):
        asyncio.run(scenario())


def test_bus_mode_requests_zero_once_when_grid_stalls():
    async def scenario() -> None:
        config = live_config()
        config = replace(config, control=replace(config.control, live_max_measurement_age_s=0.05))
        bus = MeasurementBus()
        battery = RecordingBattery()
        service = LiveControlService(
            config=config,
            output_databases=[],
            batteries={"test_live": battery},
            bus=bus,
        )

        task = asyncio.create_task(service.run_forever_bus())

        try:
            await wait_until(lambda: len(battery.targets) == 1)
            assert battery.targets[0].power_w == 0.0

            # Several further timeouts must not resend the zero command.
            await asyncio.sleep(0.12)
            assert [command.power_w for command in battery.targets] == [0.0]
        finally:
            await cancel_and_wait(task)

    asyncio.run(scenario())


def test_bus_mode_requests_zero_when_household_is_missing():
    bems = config_obj.bems
    assert bems is not None
    timestamp = datetime.now(UTC)

    async def scenario() -> None:
        bus = MeasurementBus()
        battery = RecordingBattery()
        service = LiveControlService(
            config=live_config(),
            output_databases=[],
            batteries={"test_live": battery},
            bus=bus,
        )

        bus.publish(
            [
                Measurement(
                    timestamp,
                    bems.inputs.grid.source,
                    bems.inputs.grid.metric,
                    500.0,
                    "W",
                )
            ]
        )
        task = asyncio.create_task(service.run_forever_bus())

        try:
            await wait_until(lambda: len(battery.targets) == 1)
            assert battery.targets[0].power_w == 0.0
        finally:
            await cancel_and_wait(task)

    asyncio.run(scenario())


def test_bus_mode_requests_zero_when_household_is_stale():
    timestamp = datetime.now(UTC)
    config = live_config()
    config = replace(config, control=replace(config.control, live_max_measurement_age_s=3))

    async def scenario() -> None:
        bus = MeasurementBus()
        battery = RecordingBattery()
        service = LiveControlService(
            config=config,
            output_databases=[],
            batteries={"test_live": battery},
            bus=bus,
        )
        points = input_measurements(timestamp)
        points[1] = replace(points[1], timestamp=timestamp - timedelta(seconds=5))
        bus.publish(points)
        task = asyncio.create_task(service.run_forever_bus())

        try:
            await wait_until(lambda: len(battery.targets) == 1)
            assert [command.power_w for command in battery.targets] == [0.0]
        finally:
            await cancel_and_wait(task)

    asyncio.run(scenario())


def test_live_service_requires_an_input_source():
    with pytest.raises(ValueError, match="input_database or bus"):
        LiveControlService(
            config=live_config(),
            output_databases=[],
            batteries={"test_live": RecordingBattery()},
        )


def test_bus_mode_requires_a_bus():
    service = LiveControlService(
        config=live_config(),
        input_database=MemoryDatabase(),
        output_databases=[],
        batteries={"test_live": RecordingBattery()},
    )

    with pytest.raises(RuntimeError, match="measurement bus"):
        asyncio.run(service.run_forever_bus())


def test_live_service_initialize_configures_device_limits_after_identity_check():
    battery = RecordingBattery()
    service = LiveControlService(
        config=live_config(),
        input_database=MemoryDatabase(),
        output_databases=[],
        batteries={"test_live": battery},
    )

    asyncio.run(service.initialize())

    assert battery.configured_discharge_limit_w == 3000


def test_live_service_initialize_blocks_when_identity_is_not_allowed():
    battery = RecordingBattery()
    battery.fail_identity = True
    service = LiveControlService(
        config=live_config(),
        input_database=MemoryDatabase(),
        output_databases=[],
        batteries={"test_live": battery},
    )

    with pytest.raises(ConnectionError, match="mock identity read failed"):
        asyncio.run(service.initialize())

    assert battery.configured_discharge_limit_w is None


def test_live_service_update_config_reapplies_device_limit():
    battery = RecordingBattery()
    settings = live_config()
    service = LiveControlService(
        config=settings,
        input_database=MemoryDatabase(),
        output_databases=[],
        batteries={"test_live": battery},
    )
    updated_device = replace(settings.devices[0], max_output_power_w=1200)

    asyncio.run(service.update_config(replace(settings, devices=[updated_device])))

    assert battery.configured_discharge_limit_w == 1200


def no_solar_measurements(timestamp: datetime) -> list[Measurement]:
    """Create a fresh no-solar/no-load sample using configured source names."""
    bems = config_obj.bems
    assert bems is not None
    return [
        Measurement(timestamp, bems.inputs.grid.source, bems.inputs.grid.metric, 0, "W"),
        Measurement(timestamp, bems.inputs.household.source, bems.inputs.household.metric, 0, "W"),
        Measurement(timestamp, bems.inputs.pv.source, bems.inputs.pv.metric, 0, "W"),
    ]


class SocBattery(RecordingBattery):
    """Recording battery with configurable SOC for recovery tests."""

    def __init__(self, *, soc_percent: float, capacity_wh: float = 1000.0) -> None:
        super().__init__()
        self.soc_percent = soc_percent
        self.capacity_wh = capacity_wh

    async def get_state(self) -> BatteryState:
        if self.fail_reads:
            raise ConnectionError("mock read failed")
        return BatteryState(
            self.timestamp,
            self.soc_percent,
            self.capacity_wh * self.soc_percent / 100.0,
            max(0, self.power_w),
            max(0, -self.power_w),
        )


def recovery_config(**control_overrides):
    """Live config with deterministic min-SOC recovery defaults for tests."""
    config = live_config()
    profile = replace(
        config.profiles[config.devices[0].profile],
        min_soc_percent=11.0,
        max_soc_percent=100.0,
        capacity_wh=1000.0,
        max_charge_power_w=1000.0,
        max_discharge_power_w=1000.0,
        charge_efficiency=1.0,
        discharge_efficiency=1.0,
    )
    control_values = {
        "max_output_power_w": 1000.0,
        "min_soc_recovery_enabled": True,
        "min_soc_recovery_threshold_percent": 2.0,
        "min_soc_recovery_power_w": 600.0,
        "min_soc_recovery_solar_quiet_s": 3600.0,
        **control_overrides,
    }
    control = replace(config.control, **control_values)
    device = replace(config.devices[0], max_output_power_w=1000.0)
    return replace(config, profiles={**config.profiles, device.profile: profile}, devices=[device], control=control)


def test_min_soc_recovery_charges_when_below_threshold():
    timestamp = datetime(2026, 10, 18, 12, tzinfo=UTC)
    input_database = MemoryDatabase(no_solar_measurements(timestamp))
    battery = SocBattery(soc_percent=9.0)
    service = LiveControlService(
        config=recovery_config(),
        input_database=input_database,
        output_databases=[],
        batteries={"test_live": battery},
    )

    assert asyncio.run(service.run_once(now=timestamp + timedelta(seconds=1))) == 1
    assert [command.power_w for command in battery.targets] == [600.0]


def no_solar_charging_measurements(timestamp: datetime, charge_w: float) -> list[Measurement]:
    """No-solar/no-household sample consistent with an active battery charge from grid."""
    bems = config_obj.bems
    assert bems is not None
    return [
        Measurement(timestamp, bems.inputs.grid.source, bems.inputs.grid.metric, charge_w, "W"),
        Measurement(timestamp, bems.inputs.household.source, bems.inputs.household.metric, 0, "W"),
        Measurement(timestamp, bems.inputs.pv.source, bems.inputs.pv.metric, 0, "W"),
    ]


def test_min_soc_recovery_does_not_trigger_above_threshold():
    timestamp = datetime(2026, 10, 18, 12, tzinfo=UTC)
    input_database = MemoryDatabase(no_solar_measurements(timestamp))
    battery = SocBattery(soc_percent=10.0)
    service = LiveControlService(
        config=recovery_config(),
        input_database=input_database,
        output_databases=[],
        batteries={"test_live": battery},
    )

    assert asyncio.run(service.run_once(now=timestamp + timedelta(seconds=1))) == 1
    assert all(command.power_w != 600.0 for command in battery.targets)


def test_min_soc_recovery_stops_after_half_percent_hold():
    t0 = datetime(2026, 10, 18, 12, tzinfo=UTC)
    input_database = MemoryDatabase(no_solar_measurements(t0))
    battery = SocBattery(soc_percent=9.0)
    service = LiveControlService(
        config=recovery_config(),
        input_database=input_database,
        output_databases=[],
        batteries={"test_live": battery},
    )

    assert asyncio.run(service.run_once(now=t0 + timedelta(seconds=1))) == 1
    assert battery.targets[-1].power_w == 600.0

    # Reached min SOC: keep charging through the half-percent hold window.
    t1 = t0 + timedelta(seconds=10)
    battery.soc_percent = 11.0
    input_database.measurements.extend(no_solar_charging_measurements(t1, 600.0))
    assert asyncio.run(service.run_once(now=t1 + timedelta(seconds=1))) == 1
    assert battery.targets[-1].power_w == 600.0
    assert service._min_soc_recovery_active["test_live"] is True

    t2 = t0 + timedelta(seconds=20)
    input_database.measurements.extend(no_solar_charging_measurements(t2, 600.0))
    assert asyncio.run(service.run_once(now=t2 + timedelta(seconds=1))) == 1
    assert battery.targets[-1].power_w == 600.0

    # 1000Wh * 0.5% / (600W * 1.0) = 30s hold after reaching min SOC at t1.
    t3 = t0 + timedelta(seconds=41)
    input_database.measurements.extend(no_solar_charging_measurements(t3, 600.0))
    assert asyncio.run(service.run_once(now=t3 + timedelta(seconds=1))) == 1
    assert battery.targets[-1].power_w == 0.0
    assert service._min_soc_recovery_active["test_live"] is False


def test_min_soc_recovery_interrupted_by_solar_and_waits_one_hour():
    t0 = datetime(2026, 10, 18, 12, tzinfo=UTC)
    input_database = MemoryDatabase(no_solar_measurements(t0))
    battery = SocBattery(soc_percent=9.0)
    service = LiveControlService(
        config=recovery_config(),
        input_database=input_database,
        output_databases=[],
        batteries={"test_live": battery},
    )

    assert asyncio.run(service.run_once(now=t0 + timedelta(seconds=1))) == 1
    assert battery.targets[-1].power_w == 600.0

    # Solar appears -> recovery must stop immediately (normal solar/control path takes over).
    t1 = t0 + timedelta(seconds=10)
    input_database.measurements.extend(input_measurements(t1))  # includes pv=200W
    assert asyncio.run(service.run_once(now=t1 + timedelta(seconds=1))) == 1
    assert battery.targets[-1].power_w != 600.0
    assert service._min_soc_recovery_active["test_live"] is False

    # No solar, but less than 1h since last solar sample -> no forced recovery restart.
    t2 = t1 + timedelta(minutes=30)
    battery.power_w = 0.0
    input_database.measurements.extend(no_solar_measurements(t2))
    assert asyncio.run(service.run_once(now=t2 + timedelta(seconds=1))) == 1
    assert battery.targets[-1].power_w == 0.0

    # After 1h without solar, recovery may start again.
    t3 = t1 + timedelta(hours=1, seconds=1)
    input_database.measurements.extend(no_solar_measurements(t3))
    assert asyncio.run(service.run_once(now=t3 + timedelta(seconds=1))) == 1
    assert battery.targets[-1].power_w == 600.0


def test_min_soc_recovery_disabled_does_not_charge():
    timestamp = datetime(2026, 10, 18, 12, tzinfo=UTC)
    input_database = MemoryDatabase(no_solar_measurements(timestamp))
    battery = SocBattery(soc_percent=9.0)
    service = LiveControlService(
        config=recovery_config(min_soc_recovery_enabled=False),
        input_database=input_database,
        output_databases=[],
        batteries={"test_live": battery},
    )

    assert asyncio.run(service.run_once(now=timestamp + timedelta(seconds=1))) == 1
    assert all(command.power_w != 600.0 for command in battery.targets)


def test_min_soc_recovery_respects_global_and_device_power_limits():
    timestamp = datetime(2026, 10, 18, 12, tzinfo=UTC)
    input_database = MemoryDatabase(no_solar_measurements(timestamp))
    battery = SocBattery(soc_percent=9.0)
    config = recovery_config(min_soc_recovery_power_w=1200.0, max_output_power_w=500.0)
    config = replace(config, devices=[replace(config.devices[0], max_output_power_w=400.0)])
    service = LiveControlService(
        config=config,
        input_database=input_database,
        output_databases=[],
        batteries={"test_live": battery},
    )

    assert asyncio.run(service.run_once(now=timestamp + timedelta(seconds=1))) == 1
    assert [command.power_w for command in battery.targets] == [400.0]
