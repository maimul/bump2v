# Security policy

## Supported versions

Fixes land in the newest 1.x release. The moving `v1` tag of the GitHub Action and the
`ghcr.io/maimul/bump2v:1` image follow it.

## Reporting a vulnerability

Please report it privately through GitHub: on the repository's **Security** tab, choose
**Report a vulnerability**. Don't open a public issue for it.

You'll get an answer within a week. When the fix is out, it ships as a new release with the
advisory published on the same tab.

## How releases are protected

- PyPI releases are uploaded through Trusted Publishing from `pypi-publish.yml`: there is no
  stored PyPI token, and PyPI keeps an attestation for every file.
- The release workflow runs the full test suite on Linux, macOS and Windows before it uploads.
- Every action a workflow uses is pinned to a full commit SHA, and Dependabot proposes updates.
- bump2v has no runtime dependencies, and CI fails if a release would add one.
