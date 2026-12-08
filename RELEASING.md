# Releasing

The repository has two release streams with independent version numbers.

| | Library `aionilan` | Integration `nilan_cts700` |
| --- | --- | --- |
| Version | `version` in `packages/aionilan/pyproject.toml` | `version` in `custom_components/nilan_cts700/manifest.json` |
| Changelog | `packages/aionilan/CHANGELOG.md` | `CHANGELOG.md` |
| Tag | `aionilan-v<version>`, without a GitHub Release | `v<version>`, with a GitHub Release |
| Workflow | **Publish library** (`publish-library.yml`) | **Release** (`release.yml`) |
| Delivered through | PyPI, with trusted publishing | The Home Assistant Marketplace (HACS), which reads GitHub Releases |

Library tags never get a GitHub Release, so the Marketplace never offers a library tag as an
integration version. The integration pins an exact library version (`aionilan==<version>` in
`manifest.json`), so a library version must be on PyPI before an integration release can use it.

## One-time setup

### PyPI trusted publisher

The library is published with short-lived OpenID Connect credentials; no PyPI API token exists or
is needed. Before the first release, add a pending publisher on PyPI under **Your account** >
**Publishing** > **Add a new pending publisher** > **GitHub**:

| Setting | Value |
| --- | --- |
| PyPI project name | `aionilan` |
| Owner | `matej` |
| Repository name | `homeassistant-nilan` |
| Workflow name | `publish-library.yml` |
| Environment name | `pypi` |

The first successful publish creates the project, and the pending publisher becomes a regular
trusted publisher. PyPI can still refuse a new project name, for example when it is too similar to
an existing one; this cannot be checked in advance.

### GitHub repository

- Create the environment `pypi` under **Settings** > **Environments**. Limit its deployments to
  tags matching `aionilan-v*`, and require a reviewer if you want to approve each upload.
- Set a repository description and topics, and keep issues enabled. The HACS validation in
  `validate.yml` and the catalog require them.
- Enable private vulnerability reporting in the repository's security settings, so that the flow
  described in `SECURITY.md` is available.

## Release the library

1. In a pull request, update `version` in `packages/aionilan/pyproject.toml` to a version that is
   not yet on [PyPI](https://pypi.org/project/aionilan/), and document the changes in
   `packages/aionilan/CHANGELOG.md`. `aionilan.__version__` is read from the package metadata, so
   no other file holds the version.
2. Merge the pull request after all required checks pass.
3. Tag the merge commit on `main` and push the tag:

   ```sh
   git switch main
   git pull
   git tag aionilan-v0.1.0
   git push origin aionilan-v0.1.0
   ```

   Do not create a GitHub Release for this tag.
4. Monitor the **Publish library** workflow. It fails unless the tag equals `aionilan-v` plus the
   version in `pyproject.toml` and points to a commit on `main`. It then runs the library tests,
   builds and checks the sdist and wheel, and publishes them to PyPI with attestations.
5. Confirm the new version on PyPI.

## Release the integration

1. In a pull request:
   - update `version` in `custom_components/nilan_cts700/manifest.json`;
   - if the integration needs a different library version, update the `aionilan==` pin in the same
     file; that version must already be on PyPI;
   - if the release needs a newer Home Assistant, update `homeassistant` in `hacs.json`;
   - document the changes in `CHANGELOG.md` and replace "Unreleased" in the version heading with
     the release date.
2. Merge the pull request after all required checks pass.
3. Create and publish a GitHub Release from `main` with the exact tag `v<version>`, for example
   `v0.1.0`. Use the changelog section as the release notes: the Marketplace shows them in the
   update entity.
4. Monitor the **Release** workflow. It fails unless the tag equals `v` plus the manifest version,
   the pre-release setting matches the version, the tag points to a commit on `main`, and the
   pinned `aionilan` version is available on PyPI. It then runs hassfest and the integration tests.
5. If the workflow fails, delete the release and its tag, fix the cause in a pull request, and
   release again.

Only a plain `MAJOR.MINOR.PATCH` version, such as `0.1.0`, is a stable release. Any other version,
such as `0.2.0b1`, must be published as a GitHub pre-release, and a stable version must not be.
Marketplace users only get pre-releases when they turn on the repository's **Pre-release** switch.

New releases do not reach users at once. Users who added the repository from a link get them
through the GitHub API every 48 hours, and only with a GitHub connection.

## First release

1. Complete the one-time setup.
2. Release the library as `aionilan-v0.1.0`.
3. Release the integration as `v0.1.0`; its manifest pins `aionilan==0.1.0`.
