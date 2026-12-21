# Repository guide for coding agents

## Project overview

`homeassistant-nilan` holds two Python projects for Nilan Compact P units with the older,
non-touchscreen CTS 700 controller:

- `nilan_cts700`, a Home Assistant custom integration in `custom_components/nilan_cts700/`,
  installed through the Home Assistant Marketplace (HACS) from GitHub Releases;
- `aionilan`, a dependency-free asyncio library in `packages/aionilan/` with a Modbus TCP client
  and the CTS 700 register map, published to PyPI.

Both are a port of the Homebridge plugin `homebridge-nilan` 2.0.0-beta.4 (git `e305116`), whose
behaviour on hardware is the reference. When a behaviour is unclear, compare with the plugin's
`src/cts700Modbus.ts`, `src/compactPAccessory.ts` and `src/cts700TargetResolver.ts`. References in
comments such as `Acc:145-149` use the line numbers of 2.0.0-beta.3 (git `3594a4a`). Version 0.1.0b1
has run on one unit: all reads, and writes of the room temperature, fan speed and ventilation pause.

Prefer focused changes that keep device behaviour, the request sequence, and device and entity
identities stable over broad rewrites.

## Repository map

- `custom_components/nilan_cts700/` is the integration:
  - `__init__.py` sets up, unloads and removes config entries.
  - `manifest.json` holds the integration `version` and the exact `aionilan==` pin.
  - `const.py` holds constants such as `DOMAIN`, the 10 s update interval, and the Store key.
  - `device.py` is the only place that constructs `ModbusTcpClient` and `CTS700`; tests patch
    `custom_components.nilan_cts700.device.ModbusTcpClient` and `.CTS700`.
  - `coordinator.py` holds `NilanCoordinator` (polling, warnings, write helpers, persistence of the
    override snapshot), the `CTS700Data` snapshot that entities read, and the typed
    `NilanConfigEntry` alias.
  - `config_flow.py` has the user, reconfigure and options flows.
  - `entity.py` is the `NilanEntity` base class; `climate.py`, `fan.py`, `water_heater.py`,
    `sensor.py` and `button.py` are the platforms; `diagnostics.py` is the diagnostics download.
  - `translations/en.json` is the only source of UI strings (there is no `strings.json`);
    `icons.json` holds entity icons; `quality_scale.yaml` tracks quality-scale rules;
    `brand/icon.png` is the brand icon.
- `tests/` holds the integration tests, written with `pytest-homeassistant` (fixtures from
  `pytest_homeassistant.common`, not the retired `pytest-homeassistant-custom-component`).
- `packages/aionilan/` is the library, with its own `pyproject.toml`, `requirements_dev.txt`,
  README, CHANGELOG, LICENSE and tests, so it can be split into its own repository:
  - `src/aionilan/exceptions.py` defines the `NilanError` hierarchy.
  - `src/aionilan/modbus.py` defines the `ModbusTransport` protocol and `ModbusTcpClient`.
  - `src/aionilan/cts700/` holds the register map: `const.py` (`Register`, bounds), `models.py`
    (enums and frozen dataclasses), `codec.py` (pure encoding and decoding, `js_round`),
    `schedule.py` (week program parsing and active-record selection), `device.py` (`CTS700`) and
    `resolver.py` (`TargetResolver` and the snapshot format).
  - `tests/` uses plain pytest and pytest-asyncio with a fake transport and scripted connections.
- `docs/register-map.md` is the protocol reference; `docs/homekit-bridge.md` and
  `docs/migrating-from-homebridge.md` are user guides. `docs/images/` holds the README graphics.
  The README links them with absolute `https://github.com/matej/homeassistant-nilan/raw/main/...`
  URLs: HACS needs absolute URLs, and unlike `raw.githubusercontent.com` URLs these also load
  while the repository is private.
- `.github/workflows/`: `ci.yml` (lint, type checks, library and integration tests), `validate.yml`
  (hassfest and the HACS action), `publish-library.yml` (PyPI trusted publishing on `aionilan-v*`
  tags), `release.yml` (checks for integration GitHub Releases), `codeql.yml` and
  `dependency-review.yml`. Follow `RELEASING.md`.
- The root `pyproject.toml` only configures pytest, Ruff and mypy for the integration and its
  tests; it is not a package. `requirements_test.txt` defines the integration environment.
  `hacs.json` sets the minimum Home Assistant version (2026.11.0).

## Environment and commands

Use two virtual environments. The library supports Python 3.13 and 3.14; the integration needs
Python 3.14 (Home Assistant requires 3.14.2 or newer).

Library:

```sh
cd packages/aionilan
python3.13 -m venv .venv        # or python3.14
. .venv/bin/activate
pip install -r requirements_dev.txt
ruff check .
ruff format --check .
mypy
pytest --cov=aionilan --cov-fail-under=95
python -m build && twine check dist/*   # packaging check; CI runs it on Python 3.14
```

Integration, from the repository root:

```sh
python3.14 -m venv .venv
. .venv/bin/activate
pip install -r requirements_test.txt    # pytest-homeassistant and the library in editable mode
ruff check .
ruff format --check .
mypy custom_components tests
pytest --cov=custom_components/nilan_cts700 --cov-fail-under=95
```

The root Ruff configuration excludes `packages/`; lint the library from its own directory, as CI
does. hassfest and the HACS action run in CI. To run hassfest locally, use Docker:
`docker run --rm -v "$PWD":/github/workspace ghcr.io/home-assistant/hassfest`.

Never run the integration against a real controller as routine validation. A development Home
Assistant instance with this integration configured connects to and can write to real hardware.

## Implementation constraints

- Week-schedule support only reads controller state and must never write schedule values into
  user registers. Only explicit user actions (a service call on an entity) may write the room
  temperature, hot-water temperature, fan speed, ventilation mode, pause, or filter resets. The
  coordinator's poll calls no setter; keep the test that asserts this. Do not exercise live writes
  without explicit user authorization and a known test device.
- The pause register (4727) is shared: bit 0 pauses ventilation, bit 1 pauses hot water. Change
  it only through `CTS700.set_ventilation_paused` and `set_dhw_paused`, which do a single-bit
  read-modify-write serialized by a lock. Do not add a public API that writes the whole register.
  Review the climate, fan and water heater entities together when changing pause or mode
  behaviour.
- Registers first read in plugin 2.0 (inlet fan output 4699, system working mode 1047, filter
  counters 1326 to 1329) are optional: a Modbus exception or an out-of-range value yields `None`,
  and the integration falls back (user fan target, user temperature targets, unknown filter
  sensors) with a log-once warning. Timeouts and connection errors still fail the poll. Read any
  newly added register the same way, because no installation has exercised it on hardware.
- One TCP connection per controller and one request in flight: `ModbusTcpClient` serializes every
  exchange and connect under one FIFO lock. The controller accepts a single Modbus client. Never
  open a second connection to a configured controller; the config flow aborts a duplicate host
  before any I/O, and reconfigure disconnects the running client before it probes a new address.
- Modbus TCP uses port 502, unit ID 1, a 5-second timeout, and a 10-second reconnect delay.
  Transaction IDs wrap after 255, as in the plugin; higher ones are unproven on hardware.
  Timeouts, socket errors and malformed frames drop the link, and requests inside the delay fail
  without I/O. Modbus exception responses and write-echo mismatches keep the link.
- Register addresses, counts, byte offsets, signedness, endianness, bounds, and scaling in
  `aionilan.cts700` are protocol contracts, documented in `docs/register-map.md`. Temperatures are
  tenths of a degree Celsius on the wire. Keep the request order of a poll and do not combine
  adjacent registers into one request: it is the only sequence proven on hardware.
- `aionilan.cts700.codec.js_round` is the only rounding helper for values the plugin rounded with
  `Math.round` (ties toward positive infinity). Never use `round()`, `int(x + 0.5)` or `Decimal`
  for them. Fan speeds are rounded down.
- Device identity is the controller's MAC address (`format_mac`), used as the config entry unique
  ID and the device identifier; never the IP address. Entity unique IDs are `<mac>_<key>`, and the
  key suffixes (`climate`, `ventilation`, `hot_water`, and the sensor and button keys) are
  persistent identities. Changing them orphans entities and breaks users' dashboards, automations
  and HomeKit Bridge accessories.
- The fan reports the effective inlet fan output (4699), with the user target (4747) as fallback.
  While ventilation is on and the output is 0, the speed is unknown (`None`), never 0: HomeKit
  Bridge stores "on at 0 %" as 1 % and Apple Home could write that back.
  Never infer target ownership from it, because automatic controller functions alter it. A speed
  write writes the user target once and is never retried because of a different read-back. System
  working mode Auto does not distinguish schedule control from a temporary user override.
- The target-resolver snapshot is versioned (`SNAPSHOT_VERSION`), saved in Home Assistant's Store
  (`nilan_cts700.<entry_id>`) while an override is active, restored only within 15 minutes of
  controller time when the complete schedule record and the user targets are unchanged, and
  discarded when it is malformed, stale or ambiguous. A format change needs a new version.
- `aionilan` must not import Home Assistant and must have no third-party runtime dependencies
  (`dependencies = []`). It supports Python 3.13, so it must not use 3.14-only syntax. The
  integration uses only the public names of `aionilan` and `aionilan.cts700`, never library
  internals or sockets.
- Tests never contact hardware. Library tests use the fake transport and scripted connections;
  integration tests patch the library classes in `custom_components.nilan_cts700.device` with
  autospec mocks. Keep real controller addresses, MAC addresses, diagnostics and captures out of
  commits; use RFC 5737 addresses such as `192.0.2.1` in tests and examples.
- Keep `README.md`, `translations/en.json`, and the config and options flow handling in sync when
  adding or changing user-facing options, entities or messages.

## Code conventions

- Python is fully typed; mypy runs in strict mode for both projects. Keep public boundaries and
  protocol values explicitly typed.
- Ruff (version pinned in both requirement files) lints and formats the code with the rule set in
  the `pyproject.toml` files; the line length is 88. Write docstrings for public modules, classes
  and functions.
- Follow current Home Assistant conventions for the minimum version in `hacs.json`: entity names
  through translation keys, `has_entity_name`, entity categories, `PARALLEL_UPDATES` in every
  platform, `runtime_data` on the typed config entry, the `native_*` temperature members of
  climate and water heater, and exceptions with translation keys.
- Entities call the coordinator's write helpers, never the library directly. The library raises
  `NilanError` subclasses with short readable messages. The integration maps `NilanValueError` to
  `ServiceValidationError`, other `NilanError` subclasses to `HomeAssistantError`, and poll errors
  to `UpdateFailed`.
- Log through `LOGGER` from the integration's `const.py`, and in the library through loggers under
  the `aionilan` name (listed in `loggers` in `manifest.json`); never use `print`.
- Everything is asynchronous; do not block the event loop.
- Keep the `ruff` and `mypy` pins equal in `requirements_test.txt` and
  `packages/aionilan/requirements_dev.txt`. `pytest-homeassistant` pins the Home Assistant release
  the tests run against; it must not be older than the minimum version in `hacs.json`.
- Library and integration versions are independent. Library tags are `aionilan-v<version>` without
  a GitHub Release; integration tags are `v<version>` with a GitHub Release.
- Never add a PyPI API token. The library is published through trusted publishing from the `pypi`
  environment.
- Keep build output, coverage files, virtual environments, local Home Assistant configuration,
  logs, diagnostics downloads, credentials, and device addresses out of commits.

## Validation and handoff

Before handing off a code change:

1. Run the library commands for library changes, the integration commands for integration
   changes, and both when the library's public API changes.
2. Add or update focused tests for behaviour changes and keep the coverage gates passing: 95 % for
   the library, 95 % for the integration, and 100 % for `config_flow.py`.
3. For a change to the library's public API, update the integration in the same pull request,
   update both changelogs, and plan a library release before the integration pins it.
4. For user-visible changes, update `README.md`, `translations/en.json`, `docs/` and `CHANGELOG.md`.
5. For hardware-dependent work, clearly state what was mocked or left untested.
6. Review `git diff` and confirm that build output, local configuration, real addresses and
   unrelated formatting are absent.

Documentation-only changes do not require hardware validation. If a tool cannot be installed, for
example because the active Python version is unsupported, report that constraint rather than
treating a skipped check as a pass.
