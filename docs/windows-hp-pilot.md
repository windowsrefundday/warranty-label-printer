# Steve’s HP-only Windows pilot · one test PC only

**Hold for a signed release containing the HP change.** These are diagrams,
not screenshots. No rollout is approved. Have the maintainer confirm the
approved bootstrap tag and full commit, target version, signing key and
successful Windows checks first. Use a separate non-VA Windows 11 x64 test
account with no printer attached, Git and 64-bit Python 3.11+.

**Release owner must first [prove portability](../md/tools-and-release.md#windows-portability-gate-before-an-hp-pilot).** The release workflow copies a
virtual environment that may depend on the build machine’s Python path.
On a clean Windows test PC without that path, verify the exact signed artifact
passes its startup probe and opens safe mode from the staged version using
the checks below. Record the approved version and artifact digest. Hold the
pilot if untested or unsuccessful. Source checkout tests cannot prove this.

### 1 · Leave the old copy alone

Close the app. Record its folder and shortcut target locally. Preserve the old
checkout and back up its configuration and data securely. Leave its shortcuts,
Git remote and updater alone. The legacy updater cannot switch repositories.

```text
OLD shortcut ───► original folder + settings     KEEP CLOSED
NEW PowerShell ─► HP-Pilot\source               launch here
                         ├─ sibling data        separate cache
                         └─ sibling updates     separate versions
```

In a new PowerShell window, use these session-only settings. Keep the window
open throughout. If interrupted, stop and ask the maintainer to check the paths.

```powershell
$root = Join-Path $env:LOCALAPPDATA "HP-Pilot"
if (Test-Path $root) { throw "Pilot already exists. Stop." }
if ($env:WARRANTY_LABEL_UPDATE_MANIFEST_URL) { throw "Channel override. Stop." }
$env:WARRANTY_LABEL_DATA_DIR = Join-Path $root "data"
$env:WARRANTY_LABEL_UPDATE_ROOT = Join-Path $root "updates"
$env:WARRANTY_LABEL_DISABLE_AUTO_UPDATE = "1"
$env:TSC_PRINTER_MODE = "0"
$tag = Read-Host "Approved bootstrap tag"
git clone --branch $tag https://github.com/windowsrefundday/warranty-label-printer.git "$root\source"
if ($LASTEXITCODE -ne 0) { throw "Clone failed" }
Set-Location "$root\source"
git rev-parse HEAD
```

Compare the full commit with the independently approved value. Stop on any
difference. Run each following command separately. Stop on any error.

### 2 · Check, stage and restart

```text
setup → update → update-download → update-status → safe
        signed   package verified  pending = V     new launch
```

1. Run `.\warranty-windows.ps1 setup` then `.\warranty-windows.ps1 doctor`.
   Confirm Chromium is ready. Skip printer setup and calibration.
2. Run `.\warranty-windows.ps1 update`. The trusted launcher checks the
   canonical manifest signature and validity. Require the approved version V
   and channel. Stop on no update, mismatch or signature failure.
3. Require a verified bootstrap commit supporting the pilot digest check.
   Obtain the **Windows ZIP SHA-256** from the release owner’s clean-PC
   approval record. In the first window run this block. Stop on any error.

   ```powershell
   if (!(Select-String -Quiet -SimpleMatch -Pattern "WARRANTY_LABEL_APPROVED_SHA256" -Path .\tools\updater.py)) { throw "Unsupported bootstrap" }
   $digest = Read-Host "Approved Windows ZIP SHA-256"
   if ($digest -notmatch '^[0-9A-Fa-f]{64}$') { throw "Invalid digest" }
   $env:WARRANTY_LABEL_APPROVED_SHA256 = $digest
   ```

   The updater checks the signed target against this digest and verifies the
   downloaded ZIP before staging. It rejects an existing version directory.
   Run `.\warranty-windows.ps1 update-download` once. Require the same V
   in the staged message and in `pending_version` from
   `.\warranty-windows.ps1 update-status`. Never reset a failed update.
4. Start the app afresh with `.\warranty-windows.ps1 safe`. Wait at least
   ten seconds. Leave it open. In a second PowerShell window run:

```powershell
$root = Join-Path $env:LOCALAPPDATA "HP-Pilot"
$env:WARRANTY_LABEL_UPDATE_ROOT = Join-Path $root "updates"
Set-Location "$root\source"
.\warranty-windows.ps1 update-status
Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
  Where-Object { $_.ExecutablePath -like "$root\updates\versions\*" } |
  Select-Object -ExpandProperty ExecutablePath
```

```text
Second window   current_version = V     pending_version = null
                ...\versions\V\...\python.exe   ← running copy
First window    Physical Printing   : DISABLED (Virtual File Output Only)
```

Require all three checks. Stop if missing or inconsistent.

### 3 · Verify without paper

Use only approved non-VA test devices and an approved network. Compare each
result with the vendor record locally. Keep identifiers out of reports.

| In the first window | Expected |
| --- | --- |
| Paste the HP serial | HP and verified model and coverage dates |
| If needed, paste HP:SERIAL or HP:SERIAL:PRODUCT in one go | Matching HP result or blocked label |

Replace placeholders with label values. Require fresh live HP evidence.
A cache hit alone, mismatch, blocked lookup or access challenge means stop.
Do not bypass restrictions or use printer mode. Record only version, vendor
and pass/fail.

### Migration blocked · keep the original Dell workflow

Passing the HP test does **not** approve migration. Both the canonical and
legacy main branches reviewed can identify a Dell model but return unverified
warranty data. A Dell scan should block label creation even in virtual mode.
Steve’s installed revision and source of reported Dell results remain unknown.

Before switching, have the maintainer identify that revision and confirm
how it obtains Dell coverage. Require a trusted build that supports verified
Dell dates. For each repeat choose a fresh unused folder name such as
`HP-Pilot-02` and replace `HP-Pilot` in **both** PowerShell windows before
starting step 1. Keep previous test folders intact. Repeat the isolated safe test with approved non-VA HP and Dell
devices. Check fresh model and coverage dates against both vendor records
and require virtual output only. Stop if either fails. Keep the original
installation intact until both pass and migration is approved.

### 4 · Finish or fall back

Press **q**, close both pilot windows and leave the pilot folder for review.
Return to the original account and unchanged shortcut only for its previously
approved use. Use manual HP verification until approved. A first pilot may
have no previous managed version to roll back to. Do not reset, uninstall,
redirect shortcuts or repeat on other PCs.
