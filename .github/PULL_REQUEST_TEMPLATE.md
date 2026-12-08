## Summary

Describe the change and why it is needed.

## Validation

- [ ] Library checks pass in `packages/aionilan` (`ruff check .`, `ruff format --check .`, `mypy`, `pytest --cov=aionilan --cov-fail-under=95`), or the library is unchanged
- [ ] Integration checks pass at the repository root (`ruff check .`, `ruff format --check .`, `mypy custom_components tests`, `pytest --cov=custom_components/nilan_cts700 --cov-fail-under=95`), or the integration is unchanged
- [ ] Tests cover new or changed behavior
- [ ] `README.md`, `translations/en.json`, `docs/` and the changelogs are updated for user-visible changes
- [ ] No build output, local Home Assistant configuration, diagnostics downloads, captures or real controller addresses are committed

## Hardware impact

- [ ] This change does not alter Modbus reads, writes, register mappings, the request order, polling, or device and entity identities
- [ ] Hardware-dependent behavior was tested with mocks
- [ ] Hardware-dependent behavior was smoke-tested on a CTS 700 Compact P, or the untested scope is explained below

## Notes

Document migration steps, compatibility changes, and anything reviewers cannot verify locally.
