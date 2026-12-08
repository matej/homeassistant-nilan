# Contributing

Thanks for helping improve the Nilan CTS 700 integration and the `aionilan` library.

## Before opening a change

- Search existing issues and pull requests for related work.
- Keep changes focused. Library changes, integration changes, dependency maintenance, and
  documentation are easier to review as separate pull requests.
- Do not test against someone else's Nilan unit or commit real device addresses, MAC addresses,
  Home Assistant configuration, diagnostics downloads, credentials, logs, captures, or build
  output.

## Development setup

The repository holds two Python projects with separate virtual environments: the library in
`packages/aionilan` supports Python 3.13 and 3.14, and the integration needs Python 3.14, because
Home Assistant requires 3.14.2 or newer.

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
```

Integration, from the repository root:

```sh
python3.14 -m venv .venv
. .venv/bin/activate
pip install -r requirements_test.txt
ruff check .
ruff format --check .
mypy custom_components tests
pytest --cov=custom_components/nilan_cts700 --cov-fail-under=95
```

`requirements_test.txt` installs `pytest-homeassistant` and the library from `packages/aionilan` in
editable mode, so the integration tests run against your working copy of the library. The root Ruff
configuration excludes `packages/`; lint the library from its own directory.

Tests must use mocked Modbus I/O unless a maintainer has explicitly arranged hardware testing:
library tests use fake transports and scripted connections, and integration tests patch the
library classes. Never point a test or a development instance at a controller you do not own.

See [AGENTS.md](AGENTS.md) for the repository map, protocol invariants, identity rules, and
detailed validation guidance.

## Pull requests

- Explain the user-visible impact and root cause.
- Add regression tests for bug fixes and focused tests for new behavior.
- Keep `README.md`, `custom_components/nilan_cts700/translations/en.json`, and the config and
  options flows aligned.
- Update `CHANGELOG.md`, and `packages/aionilan/CHANGELOG.md` for library changes.
- Call out any behavior that could not be tested on a real CTS 700 Compact P.
- Preserve the device identity (the MAC address), the entity unique ID suffixes, and the format of
  the saved override snapshot unless the change intentionally includes a migration.
- A change to the library's public API needs a library release on PyPI before the integration can
  pin it.

## Reporting bugs

Include the Home Assistant version, the integration version, the controller firmware version shown
on the device page, the diagnostics download (the host and MAC address are redacted; check it
anyway), debug logs for `custom_components.nilan_cts700` and `aionilan` with addresses removed, and
clear reproduction steps. Use GitHub's private vulnerability reporting for security-sensitive
issues.

## Releases

Release maintainers should follow [RELEASING.md](RELEASING.md). The library is published by GitHub
Actions through PyPI trusted publishing; do not add a PyPI API token to the repository.
