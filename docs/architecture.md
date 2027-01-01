# WallTime architecture

WallTime is a Windows desktop utility that changes the desktop wallpaper according to a local schedule. Its dashboard and background scheduler run in separate processes, so closing the dashboard leaves automatic switching available in the system tray.

## System overview

```mermaid
flowchart TD
    UI["Tkinter dashboard"] -->|"JSON request"| Bridge["Command bridge"]
    Tray["System tray menu"] -->|"Action queue"| Controller["Background controller"]
    Bridge --> Controller
    Controller -->|"JSON reply"| UI
    Controller <-->|"Load / save"| Config["Local config.json"]
    UI -->|"Read settings"| Config
    Controller --> Scheduler["Schedule engine"]
    Controller --> Wallpaper["Image validation and conversion"]
    Wallpaper --> Windows["Windows wallpaper API"]
```

The dashboard presents the schedule and sends requests. The controller decides when to apply wallpaper changes and is responsible for saving schedule edits during normal operation. The schedule engine is independent of the GUI and Windows wallpaper API.

## Components

| Component | Source | Responsibility |
| --- | --- | --- |
| Dashboard | [ui/app.py](../ui/app.py) | Wallpaper previews, theme, countdown, schedule editor and manual controls |
| Application launcher | [main.py](../main.py) | Open or focus the dashboard and start the background process |
| Background entry point | [run_daemon.pyw](../run_daemon.pyw) | Initialize settings, logging and controller |
| Tray | [background/tray.py](../background/tray.py) | System tray menu, action queue and worker thread |
| Command bridge | [background/bridge.py](../background/bridge.py) | Exchange local JSON requests and replies between processes |
| Controller | [background/daemon.py](../background/daemon.py) | Process user actions, evaluate schedule and apply wallpaper changes |
| Models and configuration | [core/models.py](../core/models.py), [core/config.py](../core/config.py) | Validate times, weekdays and settings, then persist them atomically |
| Schedule engine | [core/scheduler.py](../core/scheduler.py) | Determine the current mode, next transition and manual override validity |
| Wallpaper integration | [system/wallpaper.py](../system/wallpaper.py) | Validate and normalize images, then call the Windows desktop API |
| Windows integration | [background/windows.py](../background/windows.py) | Named mutex for the tray and optional startup registration |
| Packaged application | [Stage4/](../Stage4/) | Build-specific dashboard, worker and Windows integration |

## How automatic switching works

1. The background worker loads the local configuration and obtains the current Windows-local time.
2. The scheduler finds the most recent enabled schedule occurrence and the next upcoming occurrence. Its weekly search supports overnight carry-over and days without a scheduled transition.
3. The scheduler checks whether automatic switching is disabled, temporarily paused or subject to a manual override.
4. When automatic application is permitted, the controller compares the current schedule slot, image path and image file metadata with its last successful application.
5. If the wallpaper needs changing, the image is validated, converted when needed and applied through `SystemParametersInfoW`.
6. The tray status reflects the result. The worker checks for actions and schedule changes on a regular interval, including after waking from sleep. A failed automatic image application is retried after a delay.

The default College and Home transitions occur at 08:00 and 17:00. A manual selection is respected until the next scheduled boundary, unless the user resumes the schedule earlier.

## Process communication

The dashboard uses local JSON files rather than a web service. A request contains a unique ID, creation time, action and optional data. The bridge writes the request atomically, and the background worker validates and dispatches it. The worker publishes a reply with the same ID; the dashboard displays confirmation or an error. A pending dashboard action must finish before another is submitted, and expired requests are rejected.

The dashboard refreshes its view approximately every 750 ms. The background controller waits for tray commands with a two-second timeout when idle. This keeps the dashboard and background loop independent.

## Data and Windows integration

- Configuration and logs live under `%APPDATA%\WallTime`.
- Appearance preferences and local dashboard request/reply files are stored alongside the configuration.
- Converted wallpaper images are cached under `%LOCALAPPDATA%\WallTime\cache`.
- Wallpaper paths are local settings. The application does not need a server, database or online account to operate.
- Pillow validates image size, dimensions and decoding, and prepares compatible images when conversion is necessary.
- Named Windows mutexes prevent duplicate dashboard and tray instances.
- Start at sign-in is optional and uses the current user's Windows Run registry entry.

## Testing and packaging

The [tests](../tests/) cover schedule boundaries, weekly carry-over, pause/resume, manual overrides, configuration validation and atomic saves, image safety, controller behavior and dashboard commands. The project has 34 automated tests.

The [build script](../Stage4/build.py) assembles the shared core and wallpaper modules with the packaged dashboard and worker in a temporary directory. It runs the automated tests, creates a windowed PyInstaller folder and runs a packaged smoke test before creating a desktop shortcut. The complete output folder must be kept together.

The repository retains the source-launch workflow at the root and the packaging-specific implementation in `Stage4/`. Both use the same scheduling and wallpaper modules.
