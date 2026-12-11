## Release Process

antipasta uses Release Please for normal releases.

Use conventional commit-style PR titles because the squash commit message is what Release Please uses to decide the next version:

- `fix: ...` for patch releases
- `feat: ...` for minor releases
- `feat!: ...` or a `BREAKING CHANGE:` footer for major releases
- `docs: ...`, `test: ...`, `refactor: ...`, `ci: ...`, and `chore: ...` for changes that usually should not create a release by themselves

After changes are merged to `main`, the Release Please workflow opens or updates a release PR. That PR owns the version bump, `CHANGELOG.md`, and release metadata. When the release PR is merged, Release Please creates the GitHub release, and the PyPI publishing workflow publishes the package using trusted publishing.

For maintainers, the usual release checklist is:

```sh
make check-ci
```

Then review the Release Please PR, confirm the version and changelog are correct, merge it, and monitor the `Publish to PyPI` workflow. For a packaging smoke test before a production release, use the manual `Publish to PyPI` workflow with the `testpypi` target.

The publishing workflow checks source and distribution versions against the tested commit, exercises the installed wheel outside the checkout, and verifies that the published wheel matches the tested artifact. Manual production dispatch requires a matching version tag. Before the first release, confirm release-app credentials, environment approvals, and trusted-publisher settings with a TestPyPI rehearsal.

The older local upload flow is not the preferred path. Avoid publishing directly from a workstation unless the automated release pipeline is unavailable and the reason is documented in the release notes or follow-up issue.
