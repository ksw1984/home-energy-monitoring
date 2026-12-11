# Changelog

All notable changes to this project will be documented in this file.

## Unreleased

## 0.14.0 - 2026-12-11

### Added

- Record completed BEMS night household baselines independently of measured-reserve use via
  `night.baseline_estimation.record`, with local `start_at` gating (no pre-start record/recompute/selection).
- Add `bems-night-baseline --from`/`--from-datetime` (default: config `start_at`) to backfill from a defined start and
  skip pre-start nights explicitly.
- Add `night.baseline_estimation.min_household_power_w` sanity check (default 50 W): post-battery-addback nights below
  the threshold are stored as invalid.

### Changed

- Decouple night-baseline recording from measured-reserve activation (`record` stores night records; `enabled` selects
  the measured reserve; fixed reserve remains fallback).
- Night-baseline selection ignores pre-start and battery-adjustment-incompatible nights to avoid mixed baseline modes.

## 0.13.0 - 2026-12-10

### Added

- Add configurable live BEMS min-SOC recovery: when SOC falls below `min_soc - min_soc_recovery_threshold_percent`,
  charge at a bounded fixed power until min SOC plus a small half-percent hold is reached. Recovery is interrupted by
  PV/normal charging and restarts only after a configurable PV-quiet window.

## 0.12.1 - 2026-11-27

### Fixed

- Calculate BEMS night household reserve from the full dusk-dawn night window duration (with configured margins) as a
  daytime build target, while shrinking the reserve during the night window so energy saved below baseline becomes
  available for heat-pump discharge.

## 0.12.0 - 2026-11-27

### Changed

- Keep the calculated BEMS night household reserve active during daytime until the next dawn+margin boundary, so
  heat-pump discharge uses only energy above the expected household reserve while household demand remains protected.

## 0.11.9 - 2026-11-26

### Fixed

- Send a best-effort zero-power shutdown failsafe to live BEMS batteries on SIGTERM/SIGINT/container stop, with timeout
  and graceful bus shutdown.

## 0.11.8 - 2026-11-26

### Fixed

- Allow formula calculator inputs to declare a `default` value used only in-memory when a measurement is missing; use
  `pv_power: default 0` so `household_power_draw` is still calculated when the Fronius inverter is offline.

## 0.11.7 - 2026-11-26

### Fixed

- Initialize and reload Zendure live devices by writing and readback-verifying `inverseMaxPower` to the effective BEMS
  discharge limit, preventing device-side caps (for example 800 W after disconnecting Zendure HEMS) from silently
  clipping requested power.

### Changed

- Quiet BEMS live logs by setting `httpx`/`httpcore` to `WARNING` and moving text-file backup writes to `DEBUG`.
- Add `bems.control.command_log_enabled` (default `false`) to disable CSV command logging while keeping
  `command_log_csv` as the path.

## 0.11.6 - 2026-11-25

### Added

- Gate heat-pump discharge with `control.min_heat_pump_sustain_s` and `control.heat_pump_reference_power_w`: a burst may
  only start when the energy above the night reserve covers the configured window at the reference load. Once started,
  it runs until the reserve is reached instead of being re-checked each cycle. Set the sustain time to 0 to keep the
  previous behaviour.

## 0.11.5 - 2026-11-25

### Changed

- Raise the shipped `live_max_measurement_age_s` to 5 s.

### Fixed

- Accept a household meter sample that is a few milliseconds newer than the grid sample when aligning live BEMS inputs,
  instead of requesting 0 W for one control cycle.
- Write live battery actual power, SOC, and stored energy with the grid sample's UTC offset so one measurement batch
  does not mix timezone representations.

## 0.11.4 - 2026-11-24

### Changed

- Store live BEMS power in kW and battery energy in kWh, matching HEMS meter units; keep controller calculations in W
  and Wh.
- Store persisted night-baseline energy and power in kWh and kW, with matching `_kwh` and `_kw` field names.
- Name the power readback attached to a command `battery_command_reported_power` to distinguish it from the requested
  setpoint and ongoing battery power.
- Rename the HEMS MQTT publish interval and BEMS database polling interval to show which process uses each setting; MQTT
  control remains message-driven.

## 0.11.3 - 2026-11-24

### Fixed

- Prevent the live mock controller from compensating battery power against unchanged HEMS meter values, which caused
  requested battery power to grow on each control cycle.
- Write healthy live status flags only when a problem occurs to reduce redundant InfluxDB points.

## 0.11.2 - 2026-11-24

### Added

- Zendure SolarFlow live adapter using the local ZenSDK HTTP API, with identity checks and explicitly gated power
  commands.
- InfluxDB command events for requested power, delivered power, and command outcome.
- Prefix live battery and stored night-baseline metrics with `battery_` and `night_`; keep firmware compatibility as an
  internal control check instead of an Influx measurement.
- Use `battery_` names in historical simulation output too, drop legacy Influx metric-name fallbacks, and keep only
  `battery_device_alive` for device read availability.
- Clarify that the night reserve covers household baseline energy through the night.
- Allow household demand to use the night reserve while limiting additional heat-pump discharge to energy above that
  reserve; write healthy status flags only when a problem occurs.
- Time-based energy integration for the live mock battery, including profile efficiency and SOC limits.

### Fixed

- Set `storage.enabled: true` in the release config so HEMS logs mark selected measurements with `X`.
- Prepare Mosquitto volume and ACL permissions in Compose, and correct the `$SYS/broker/uptime` healthcheck topic.

## 0.11.1 - 2026-11-22

### Changed

- Update runtime and development dependencies, including security fixes for HTTP, certificate, file-locking, and
  virtual-environment dependencies.
- Update the HEMS and BEMS deployment examples to use image version `0.11.1`.

### Fixed

- Restore CI compatibility with the updated Ruff and Pyrefly versions.

## 0.11.0 - 2026-11-22

### Added

- HEMS and BEMS run as independent processes and Docker images. HEMS publishes configured grid and household meter
  readings to BEMS through an authenticated Mosquitto broker; the default publication interval is 1 s and is independent
  of database storage.
- Docker Compose deployment for separate HEMS and BEMS services, plus a multi-platform GHCR release build for ARM64 and
  AMD64.
- BEMS runtime configuration reload for numeric control and power limits. If a new limit is lower, BEMS immediately
  clamps the active battery target.
- BEMS night-reserve estimation from recent measured household demand, with tools to backfill and inspect completed
  nights.
- Mock live-battery runs, command logging for battery setpoints, and CSV export of mock commands.
- Battery support for Marstek Venus E 3.0 and Anker SOLIX Solarbank Max AC, plus a local Zendure ZenSDK client.
- Fractional-second polling intervals for DLMS collectors.

### Changed

- HEMS collectors, calculators, estimators, and manager now live under `src/hems`; shared measurement types and the MQTT
  boundary live under `src/shared`.
- HEMS and BEMS use the repository-root `config.yaml`. BEMS live control consumes grid and household meter values over
  MQTT; PV is not a live input, while historical simulations and reports continue to use stored measurements.
- BEMS controller calculations compensate for measured battery charge/discharge power when deriving the grid demand
  target.
- HTTP-based collectors use asynchronous HTTPX clients.
- Per-collector `storage_interval` separates database writes from collection cadence. DLMS fast polling reads only
  `16.7.0`; cumulative energy totals `1.8.0`/`2.8.0` are read hourly on the same connection.
- The Shelly kitchen-light schedule switches off 20 minutes after sunrise and on 20 minutes before sunset, alongside its
  fixed schedule events.

### Fixed

- Stale live meter input requests 0 W from the battery, stopping charge and discharge. `max_measurement_age_s` remains
  specific to historical simulation and replay.

## 0.10.1 - 2026-10-03

### Fixed

- Log output values allow 4 decimals and align decimal point
- Fronius inverter offline polling with 300s, reverting to set interval when data can be collected.

## 0.10.0 - 2026-10-03

### Added

- Shelly Gen3 support:
    - New Shelly collectors for Shelly Plug PM Gen3 (`shelly_pm`) and Shelly switch-based devices (`shelly_switch`).
    - Shelly Gen3 collector base implementation with HTTP RPC handling and normalized units (kW, V, A, kWh).
    - Two Shelly JavaScript helper scripts for appliance finish detection (washer and dryer) and Biome-compatible
      formatting/linting configuration for those scripts.
    - Tests for Shelly collectors and RPC parsing/validation.

- Tooling:
    - Biome configuration (biome.json) and a pre-commit hook to run Biome checks on Shelly scripts.

- Configuration:
    - Example Shelly collector entries added to the default `config.yaml` (plug PM and switch devices).
    - Storage mappings for Shelly power measurements added.

### Changed

- Fronius collector:
    - Introduced a configurable HTTP timeout parameter and switched from the fixed 5s timeout to the new configurable
      `timeout` (defaults to 3s).
    - Improved SunSpec handling: the collector will reset and discard a failed SunSpec device, retry collection once,
      and avoid leaving stale SunSpec sessions open.

- DLMS / Landis+Gyr:
    - DLMS protocol now returns normalized float values and applies per-OBIS unit multipliers at protocol level so
      callers get values in the intended engineering units (e.g., W -> kW).
    - DLMS collector now explicitly converts register results to floats before creating Measurement objects.

- Collector factory and configuration:
    - Added `shelly_pm` and `shelly_switch` collector types to the factory.
    - Updated default config examples and storage sections to reference DLMS source names (`meter_grid_dlms`,
      `meter_household_dlms`) and the new Shelly sources.
    - Collector implementations now return no measurements when disabled (consistently across collectors).

- Measurement manager:
    - Simplified filtering logic for which measurements are persisted (daily metrics remain special-cased; current
      metrics no longer managed via a small fixed list).

- Tests & CI:
    - Expanded unit tests to cover Shelly collectors and updated existing tests to match renamed sources and DLMS
      behavior.
    - README and CI docs updated to reflect current tooling (Ruff formatting/linting, Pyrefly type checking, Biome for
      JS).

### Fixed

- Fronius SunSpec reliability:
    - Reset and reconnect logic prevents stale SunSpec device state; second attempt allowed before surfacing an error.

- DLMS correctness:
    - Ensure DLMS register raw values are validated, scaled with the meter-provided scaler, and then multiplied by a
      configured unit multiplier so final values are correct floats in engineering units.
    - Prevent non-numeric DLMS register responses from being returned silently.

- Collector behavior:
    - Avoid opening serial or network connections for collectors marked as disabled.
    - Ensure collector connection state is reset on serial/timeout/protocol failures so subsequent collection attempts
      can reconnect.

- Collector factory and config:
    - Fixed factory wiring and tests for newly added Shelly collector types and updated config key usage for meter
      sources.

- Documentation & tooling:
    - Fixed README and release text to match the actual lint/type-check toolchain and added Biome hook for Shelly
      scripts.

## 0.9.2 - 2026-09-27

### Fixed

- Fixed if collection fails on sunspec, reset the device. Reconnection happens on next collect.
- Fixed correct meter source name for calculation
- Formula for household draw calculation, but do not store into db
- Fix readme and release text to ruff check, format and pyrefly type check

## 0.9.1 - 2026-09-22

### Fixed

- Fixed config using correct collector names
- Fixed dlsm using unit multiplier and returning float measurement values

## 0.9.0 - 2026-09-21

### Added

- Added DLMS/COSEM support for Landis+Gyr ZMD310 electricity meters.
- Added a persistent DLMS protocol connection with:
    - IEC 62056-21 identification and baud-rate negotiation.
    - HDLC SNRM/UA negotiation.
    - DLMS AARQ/AARE association.
    - Register reads with scaler handling.
    - DLMS data-block and receiver-ready support.
- Added an HDLC frame reader that supports:
    - Partial serial reads.
    - Multiple frames in one read.
    - Buffered frame processing.
    - Frame length validation.
    - Invalid-frame rejection.
- Added DLMS metadata to OBIS definitions:
    - Logical names.
    - Short names.
    - Unit multipliers.
- Added DLMS collector tests covering connection handling, register reads, scaling, errors, timeouts, and disconnection.
- Added HDLC reader tests for complete, partial, multiple, invalid, and fragmented frames.
- Added support for separate Landis+Gyr ZMD310 IEC and DLMS collector types.
- Added configurable collector sources for distinguishing IEC and DLMS meter measurements.

### Changed

- Renamed and reorganized the IEC meter collector under the Landis+Gyr ZMD310 meter package:
    - `src/collectors/iec/` moved to `src/collectors/landys_gyr_zmd310_meter/iec/`.
    - Related tests and utility imports were updated.
- Updated collector factory configuration:
    - `landys_gyr_zmd310_meter_iec` creates the IEC collector.
    - `landys_gyr_zmd310_meter_dlms` creates the DLMS collector.
- Updated the default meter configuration:
    - DLMS meters are enabled with one-second collection intervals.
    - IEC meters remain available with slower collection intervals.
    - Separate sources are used for grid and household DLMS measurements.
- Extended OBIS definitions to support both IEC and DLMS meter access.
- Updated active meter measurements to include total active power and total import/export energy values.
- Reorganized collector definitions:
    - Collector-specific definitions are now located under `src/collectors/definitions/collectors/`.
    - Shared measurements and exceptions are now located under `src/collectors/definitions/common/`.
- Updated imports throughout collectors, calculators, estimators, databases, managers, scripts, and tests to use the new
  shared measurement module.
- Updated calculation configuration to use total active power:
    - Heat-pump power is now calculated as grid active power minus household active power.
- Updated collector implementations to return no measurements when disabled.
- Improved IEC and DLMS collector connection handling:
    - Disabled collectors do not open serial connections.
    - Already-connected collectors reuse their existing connection.
    - Connection failures reset the collector state.
    - Serial, timeout, and runtime errors trigger cleanup and disconnection.
- Updated measurement source names to use explicit Landis+Gyr IEC and DLMS identifiers.
- Updated the IEC connection diagnostic script to use the renamed Landis+Gyr IEC protocol module and logger name.
- Expanded and reorganized test coverage for the new collector package structure and source names.

### Fixed

- Fixed collector factory handling for the renamed Landis+Gyr ZMD310 IEC collector type.
- Fixed disabled collectors opening or attempting to use serial connections.
- Fixed collector connection state not being reset after serial, timeout, or protocol failures.
- Fixed DLMS register values being returned without applying the meter-provided scaler.
- Fixed DLMS protocol handling for fragmented serial responses and segmented HDLC/DLMS replies.
- Fixed invalid or incomplete HDLC frames being accepted as valid responses.
- Fixed stale IEC telegram data interfering with identification responses.
- Fixed tests and connection-lifecycle checks to use the new Landis+Gyr IEC source identifier.
- Fixed calculation configuration to use the combined active-power measurements required for heat-pump power
  calculations.

## 0.8.1 - 2026-09-17

### Fixed

- Collect measurements independent of estimation
- Fix kalman estimation to queue of 10 history entries max
- Collect Fronius metric "ac_energy_total" only at the end of the day

## 0.8.0 - 2026-09-17

### Added

- Measurement processing now keeps the latest measurement for each source and metric to support timestamp alignment
  across multiple inputs.
- Kalman estimators now support configurable lookback-based estimation.
- Formula calculations can combine measurements from multiple sources using aligned timestamps.
- Added inverter efficiency calculation support using AC power and MPPT DC power measurements.
- Added integration-test documentation for building, exporting, and running the ARM64 Docker image on a Raspberry Pi.
- Added handling for stale IEC telegrams while waiting for a valid identification response.

### Changed

- Estimator API redesigned:
    - Replace `estimate()` with `add_measurements()`, `target_timestamp()`, and `estimate_at()`.
    - Replace latency and history-size configuration with a numeric `lookback` value.
    - Estimators are now created automatically for measurements required by multi-source calculations.
- Kalman estimation changed from time-based latency to sample-based lookback:
    - `latency` was replaced by `lookback`.
    - `history_size` was removed.
    - Estimator history is now maintained without a fixed deque size.
- Measurement manager now:
    - Stores the latest measurement for each source and metric.
    - Aligns calculator inputs to a common timestamp.
    - Uses estimator output when calculations require measurements from multiple sources.
    - Processes calculator inputs only when relevant new measurements arrive.
- Formula calculations now skip calculations that would cause division by zero and log the skipped calculation at debug
  level.
- Calculator output status ordering changed so calculated and estimated markers are displayed before the
  selected-measurement marker.
- Estimator creation now derives required inputs from enabled calculator configurations instead of explicit estimator
  measurement lists.
- Configuration for estimators simplified:
    - Removed duration parsing and latency configuration.
    - Removed explicit estimator measurement lists.
    - Added `lookback` configuration.
- Configuration examples updated:
    - Heat-pump power now accounts for grid import, grid export, household import, and household export.
    - Formula units and expressions were updated to use kilowatts.
    - Kalman estimator configuration now uses `lookback`.
- IEC identification handling improved:
    - Ignores stale or incomplete telegram data.
    - Retries the identification request after detecting stale data.
    - Returns only a valid identification response.
- README expanded with local, CI, and Raspberry Pi integration-test instructions.
- README formatting and Docker command documentation improved.

### Fixed

- Formula calculations no longer fail when a denominator is zero.
- Multi-source calculations now avoid mixing measurements from different timestamps.
- Estimator and calculator integration tests updated to reflect the new lookback and timestamp-alignment behavior.
- IEC protocol handling now raises a clear error when no valid identification response is received.
- Configuration and application tests updated for the new estimator and calculator interfaces.
- Database cleanup in the application now closes every configured database instance.
-

## 0.7.0 - 2026-09-13

### Summary

- Major runtime and configuration refactor: per-collector runtime configuration, persistent-storage filtering, and
  hot-reload of config.
- Deeper Fronius support: SunSpec / Modbus measurements (MPPT, AC totals) in addition to REST API.
- IEC meter reliability and protocol hardening: persistent serial connection, robust session handling and timeouts.
- Collector manager rewritten to run collectors independently (per-collector intervals) and to be more resilient to
  individual failures.
- App lifecycle and shutdown improved (signal handling, graceful cancel/cleanup).
- Tests expanded and updated to cover new behaviour and SunSpec data.
- Tooling / CI updates (ruff/pyrefly, pre-commit changes), small packaging updates.

### Added

- Storage configuration and filtering: new storage section support and StorageFilter to persist only configured
  measurement keys (src/config/config.py, src/config/storage_filter.py).
- SunSpec / Modbus Fronius data collection: MPPT and AC total metrics via SunSpec/Modbus in addition to existing Fronius
  REST data (src/collectors/fronius_inverter/*, src/collectors/definitions/fronius.py).
- New IEC tooling script to test serial connection lifetime and handshake behavior
  (src/scripts/check_iec_connection_timeout.py).
- More collector runtime metadata (collector.source, interval, enabled) and a storage_key property on Measurement for
  precise storage control (src/collectors/definitions/measurement.py, src/collectors/base_collector.py).
- Config package: move configuration loading/structures to src/config/config.py with richer typed dataclasses and
  storage mappings.
- Collector runtime reconfiguration: Manager can update collector runtime (interval/enabled) from config file changes.

### Changed

- CollectorManager rework:
    - Collectors now run independently in their own loop/task, honoring per-collector intervals and enabling better
      isolation of failures (src/manager/collector_manager.py).
    - Config file changes are detected and applied at runtime (intervals/enabled/storage); storage filter updated on
      change.
    - Daily energy snapshot logic now tracked per-source and is concurrency-safe.
- App lifecycle:
    - Added signal handling and controlled shutdown with task cancellation; explicit event loop handling to allow
      graceful cleanup (src/app.py).
- Collectors:
    - BaseCollector receives structured runtime args (timezone, interval, enabled, source) and added configure_runtime
      ()
      helper (src/collectors/base_collector.py).
    - Collector factory uses common kwargs and honors collector-specific interval (src/collectors/collector_factory.py).
    - Open-Meteo, Rademacher, IEC collectors made timezone-aware and accept runtime source/interval flags
      (src/collectors/*).
- IEC protocol & collector:
    - IEC implementation improved: always re-uses the same physical serial connection, uses a consistent session flow,
      increased robustness to empty reads, explicit timeouts (src/collectors/iec/iec_protocol.py).
    - IecCollector now tracks connection state, opens lazily, and will mark itself disconnected if serial errors occur
      so subsequent cycles can attempt reconnect (src/collectors/iec/iec_collector.py).
- Databases:
    - InfluxDB point construction compacted; TextFile DB improved typing and timezone handling
      (src/databases/influxdb/influxdb.py, src/databases/text_file/textfiledb.py).
    - Database factory typing improvements and wiring (src/databases/database_factory.py).
- Tests:
    - Tests updated and extended (SunSpec/MPPT, IEC session behavior, manager behavior, config/storage), renamed/moved
      scripts/tests accordingly (test/*).
- Tooling and CI:
    - Bumped lint/type tooling versions and moved MyPy -> Pyrefly in CI / pre-commit; ruff formatting/lint
      improvements (pyproject, .pre-commit-config.yaml, .github/workflows/*).
    - Added pyrefly configuration and dev dependency (pyproject.toml).

### Fixed

- Collector fault-isolation: failures from a single database.store () or one collector do not stop the rest of the
  system; errors are logged and other stores/collectors continue.
- IEC protocol: improved payload extraction, robust reads, and deterministic timeouts to avoid hangs on bad serial
  devices.
- Fronius collector: gracefully handles missing REST fields now and treats None as zero where appropriate; SunSpec
  collection errors are wrapped in a dedicated exception class.
- Tests: fixed tests to assert timezone-aware datetimes and to reflect new per-collector behaviour.

## 0.6.0 - 2026-09-09

### Added

- CI: Add a deterministic CI dependency image workflow to build/push a cached "deps" image for CI
  (/.github/workflows/build-ci-image.yml).
- CI: Add a reusable "Build Container" workflow and Docker app/CI Dockerfiles to produce release images
  (/.github/workflows/build-container.yml, docker/app/Dockerfile, docker/ci/Dockerfile).
- CI: Containerized CI runners — CI jobs now use a pre-built CI image (ghcr.io/.../home-energy-monitoring-ci:latest) to
  speed up checks (Black, Ruff, MyPy, Pytest).
- Build: Multi-platform container builds enabled (linux/amd64, linux/arm64) using Buildx and QEMU in container build
  workflow.
- Deployment: Add production/dev deployment layout and example env (deployment/compose.yml, deployment/.env.example) and
  helper commands (docker/cmds.txt).
- Database: Add a TextFile database backend that persists measurements as per-day JSON Lines
  (src/databases/text_file/textfiledb.py) and register it in database factory.
- Telemetry: Add timezone config for collection and propagate it into collectors (config.yaml + src/config.py,
  BaseCollector timezone support).
- Collectors: Make collectors timezone-aware and use configured timezone when producing timestamps (Fronius, IEC,
  Rademacher, Open-Meteo collectors updated).
- Tests: Add tests for the new TextFile database and update existing tests to assert timezone handling and collector
  factory timezone propagation (test/…).
- Docs: Expand README with architecture, release workflow, and usage; add docker/cmds.txt for common commands.

### Changed

- Release automation: release workflows improved to export version/tag outputs and trigger container builds as part of
  the release flow (.github/workflows/prepare-release-pr.yml, .github/workflows/release-main.yml).
- CI workflows: CI now builds/uses a CI dependency image (build-ci-image) and references newer docker actions
  (build-push v7, login v4); workflows simplified by running linters/tests inside the CI container.
- Collector factory & config: collection timezone added and passed to collector constructors; collectors now localize
  timestamps using the configured timezone.
- Code quality / robustness:
    - Collector manager now continues storing measurements to remaining databases when one database.store () fails and
      logs exceptions (src/manager/collector_manager.py).
    - InfluxDB write logging fixed to log points correctly (src/databases/influxdb/influxdb.py).
    - Safer resource handling in TextFile database and other components.
- Project layout: application Dockerfile split into builder/runtime stages and project Docker layout reorganized
  (docker/app, docker/ci).

### Fixed

- Tests and code updated to use timezone-aware timestamps consistently (various tests updated).
- Minor logging and formatting fixes (including safer logging calls).

### Removed

- Top-level compose.yml replaced by the deployment/compose.yml layout (compose.yml deleted).

### Documentation

- README expanded with architecture, CI/release flow, deployment and local Docker instructions.
- Add docker/cmds.txt (quick Docker Compose commands) and deployment examples.

### Notes and release guidance

- The repository's pyproject.toml was previously updated to 0.5.0 — for this release please:
    1. Bump version in pyproject.toml to 0.6.0.
    2. Add the section above to CHANGELOG.md under the new `## 0.6.0 - YYYY-MM-DD` heading (move/adjust Unreleased
       section if present).
    3. Ensure CHANGELOG.md contains a short release notes paragraph (the "Suggested release summary" below is suitable).
    4. Create a release PR/dev→main and merge; the release workflow will tag and build/publish images.

Suggested short release summary (for GitHub Release notes):

- "Add CI dependency image, multi-platform container builds, timezone-aware collectors, a text-file JSONL database
  backend, and deployment compose templates. CI and release

## 0.5.0 - 2026-08-31

### Added

- Added multi platform build for linux and arm

## 0.4.0 - 2026-08-31

### Added

- Added using same timezone in measurements

## 0.3.0 - 2026-08-31

### Added

- Added TextFile based "database" to collect json lines formatted measurements.

## 0.2.3 - 2026-08-30

### Fixed

- Docker: Fix entry point

## 0.2.2 - 2026-08-30

### Added

- CI: Add required Readme to container for install
-

## 0.2.1 - 2026-08-30

### Added

- CI: Add required files

## 0.2.0 - 2026-08-30

### Added

- CI: Add a Build Container workflow to build & push container images to GHCR (/.github/workflows/build-container.yml).
- Deployment: Add a production/dev deployment compose and environment example (deployment/compose.yml,
  deployment/.env.example).
- Release automation: Release workflow now outputs version and tag and triggers a build-container job as part of the
  release flow (.github/workflows/release-main.yml).

### Changed

- Release pipeline: release-main.yml refactored/extended to:
    - export release outputs (version, tag),
    - prepare/reuse release notes file,
    - create/push release tag and GitHub Release,
    - invoke a container build job after release.
- CI/workflows: reorganized workflow responsibilities between prepare-release, release-main, and the new build-container
  workflow.

### Removed

- Top-level compose.yml removed in favor of deployment/compose.yml (deployment split & reorganization).

### Notes

- These changes add container image build & publishing and an explicit deployment layout. Recommended next steps before
  publishing a new release:
    1. Bump project version (e.g., 0.1.1) in `pyproject.toml`.
    2. Add a release section for the new version in CHANGELOG.md (move the above "Unreleased" into
       `## 0.1.1 - YYYY-MM-DD` when ready).
    3. Merge dev → main (release PR) so the release-main workflow can create the tag and publish artifacts (the new
       build-container job will then build/push the container).

## 0.1.0 - 2026-08-29

First version with basic functionality to monitor grid meters, pv inverter, environment sensor, weather reports.

### Added

- **Collector Factory** - Dynamic collector pattern implementation for flexible data
  collection ([#39](https://github.com/ksw1984/home-energy-monitoring/pull/39))
- **Weather Forecast Integration** - Added weather forecast data collection
  capabilities ([#30](https://github.com/ksw1984/home-energy-monitoring/pull/30))
- **Dual Meter Support** - Added second meter for household vs grid energy
  tracking ([#26](https://github.com/ksw1984/home-energy-monitoring/pull/26))
- **Time-Dependent Inverter Data** - Collect time-dependent power and energy data from Fronius
  inverter ([#14](https://github.com/ksw1984/home-energy-monitoring/pull/14))
- **Rademacher Environment Sensor** - Data collection from Rademacher
  Umweltsensor ([#13](https://github.com/ksw1984/home-energy-monitoring/pull/13))
- **Fronius Inverter Integration** - Basic Fronius inverter data
  retrieval ([#6](https://github.com/ksw1984/home-energy-monitoring/pull/6))
- **Persistent Intermediate Storage** - Data persistence layer for reliable
  collection ([#8](https://github.com/ksw1984/home-energy-monitoring/pull/8))
- **Grafana & InfluxDB Integration** - Docker support and local database
  testing ([#10](https://github.com/ksw1984/home-energy-monitoring/pull/10))
- **Daily/Monthly Meter Reporting** - Log meter readings at 000 for reporting
  purposes ([#36](https://github.com/ksw1984/home-energy-monitoring/pull/36))

### Improved

- **Logging** - Integrated comprehensive logging throughout the
  application ([#37](https://github.com/ksw1984/home-energy-monitoring/pull/37))
- **Code Quality** - Workflow setup with pre-commit hooks, ruff, black, and mypy
  configuration
  ([#19](https://github.com/ksw1984/home-energy-monitoring/pull/19), [#22](https://github.com/ksw1984/home-energy-monitoring/pull/22), [#21](https://github.com/ksw1984/home-energy-monitoring/pull/21))
- **Test Coverage** - Improved test coverage ([#31](https://github.com/ksw1984/home-energy-monitoring/pull/31))

### Other

- **Documentation** - Added badges to README ([#20](https://github.com/ksw1984/home-energy-monitoring/pull/20))
- **Project Setup** - Initial basic project setup ([#5](https://github.com/ksw1984/home-energy-monitoring/pull/5))
