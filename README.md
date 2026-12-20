# Kasit AI Power Timer

A compact Persian-friendly Windows desktop power timer and local resource monitor by Kasit AI.

- **Duration** counts down from an entered number of hours and minutes; 01:00 is exactly one hour.
- **Clock time** uses the Windows system clock and rejects a time that has already passed today.
- Warns before shutdown/sleep, with cancel and a ten-minute postponement.
- Displays resource usage using fresh Windows samples; stale readings do not trigger warnings.
- Reviews open windows and only sends a normal close request after a selection and confirmation. It does not force-close apps.
- A borderless, pinned widget with a safe demo mode. Battery limits are reminders, not hardware charge controls.

## Demo and verification

Run `Power-Demo.cmd` from the source folder using its Python virtual environment, or run `PowerTimer.exe --demo` from a build. Demo mode never requests a real shutdown, sleep, or application close. The short demo button runs a 15-second simulated countdown.

Run `PowerTimer.exe --release-check` for the packaged no-effect smoke test. The timer, rendering, and native minimize/hide recovery are checked without scheduling a real power action.

## Build on Windows

Create `.venv` with Python including Tk; install the version of PyInstaller listed in `requirements-build.txt` and install Inno Setup 6. Run `Build-Power.ps1 -IsccPath "C:\path\to\ISCC.exe"`. Build artifacts go to `release\1.1.1`; output folders, virtual environments, installed data and local backups are excluded from source control.

No network calls or analytics are used by the app. No Store approval is implied.
