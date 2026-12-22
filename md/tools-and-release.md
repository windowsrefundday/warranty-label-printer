# Tools and public release

## Release audit

Run `python tools/release_audit.py` before committing or publishing. It rejects
runtime data, environment files, local paths, secret-like values,
non-synthetic warranty identifiers, unapproved binary files, and workflow
actions that are not pinned to immutable revisions.

## Application release contract

Managed artifacts are ZIP files containing `release.json`, `app/`, a copied
Python runtime, and (when available) a bundled browser runtime. Build them with
`tools/package_release.py` and produce signed `update-manifest.json` metadata
with `tools/sign_manifest.py`. The manifest uses Ed25519 signatures, explicit
platform targets, bounded artifact sizes, SHA-256 digests, expiry timestamps,
and a minimum launcher version.

The signing private key must remain outside the repository and be injected only
into the protected release workflow. The public key is pinned in
`tools/updater.py`; rotate it by overlapping old and new keys in a launcher
release. Before enabling the tag workflow, configure the
`UPDATE_SIGNING_KEY_B64` secret with the URL-safe Base64 encoding of exactly 32
raw Ed25519 private-key bytes (Base64 padding is optional) corresponding to the
pinned public key; the signer refuses a mismatched key. Publish artifacts first and promote the signed manifest only after
clean Windows and macOS installation, restart, rollback, and safe-mode checks
pass. Never use `git pull` or an in-place `.venv` mutation as the update path.

## History and visibility

The working tree audit is not a history scrub. Before publishing a repository
that previously contained sensitive data:

1. Keep the source repository private while creating a fresh backup mirror.
2. Build an uncommitted replacement map and rewrite every reachable ref.
3. Verify the rewritten history from fresh clones, including hidden refs and
   tags.
4. Confirm no serials, warranty exports, credentials, caches, labels, local
   paths, or environment files remain.
5. Apply branch protection and security settings.
6. Change visibility only after the fresh-clone release gate passes.

Never place replacement maps, raw vendor responses, operational labels, or
credentials in the repository.

## Windows portability gate before an HP pilot

**Release owner prerequisite.** Hold the [HP pilot](../docs/windows-hp-pilot.md)
until the exact signed candidate passes on clean Windows. The tag workflow
runs `venv --copies`. Packaging copies that directory unchanged, including
`pyvenv.cfg`. Its base Python home may exist only on the build runner.
A successful source CI run or file-existence check cannot establish portability.

### Separate release-engineering work

Select a supported redistributable Windows x64 Python runtime, pin and verify
its origin and digest, and review redistribution terms. Package the standard
library, native DLLs and dependencies, including pywin32 and Playwright.
Preserve the existing launcher's `runtime/Scripts/python.exe` contract or
plan a compatible launcher transition first. Keep updater trust checks intact.

1. Build an unsigned test ZIP through the same packaging path without release
   credentials. Record the build interpreter's base path for comparison.
   Extract the trusted local test build into a new path containing spaces on a
   disposable Windows VM without that base path. Use no printer, no user site
   packages, no Python environment overrides and no network for this smoke test.
2. From the extracted app directory use the packaged interpreter to inspect
   `sys.executable`, `sys.base_prefix` and `sys.path`. Require the runtime and
   standard library to resolve inside the package. Import `win32print`, `yaml`,
   `qrcode`, `cryptography` and `playwright.sync_api`. Point
   `PLAYWRIGHT_BROWSERS_PATH` at the extracted browsers directory and launch
   bundled Chromium with a local synthetic page. Close it and run
   `..\runtime\Scripts\python.exe main.py --diagnose`. Require exit zero,
   supported OS, writable isolated data and browser readiness. Missing printer
   hardware is expected. Repeat from a second extraction path.
3. Separately test the exact signed candidate through the approved release
   validation channel on a fresh VM with bootstrap Python at a different path.
   Require signature, expiry, target and digest verification before staging.
   If no approved pre-promotion validation channel exists, stop. Never skip
   validation or change an installed updater to run this test.
4. Follow the pilot's isolated staging and safe launch steps. Verify the
   pending version clears, current version and running executable match the
   candidate, physical printing stays disabled and a second launch succeeds.
   Test rollback separately with a prior known-good managed version in a
   disposable profile. Record version, digest, OS and pass/fail only.
   A first installation cannot demonstrate rollback to a previous build.

Neither the unsigned smoke test nor startup success verifies live vendor data.
