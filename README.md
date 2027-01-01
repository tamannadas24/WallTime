# 🕒 WallTime

**Your desktop, in its own time.**

WallTime is a lightweight Windows desktop application that automatically switches wallpapers according to your daily schedule.

Designed for people who want different desktop environments for studying, working and relaxing.

## Dashboard

### Dark mode

![WallTime dashboard in dark mode](docs/dashboard.webp)

### Light mode

![WallTime dashboard in light mode](docs/dashboard-light.webp)

## Features

- Automatic wallpaper switching
- Customizable scheduling
- College and Home modes
- Manual wallpaper override
- Live countdown to the next switch
- Dark and light themes
- System tray integration
- Optional launch at Windows sign-in
- Temporary pause and resume
- Image validation and format conversion
- Persistent local configuration

## Default Schedule

| Mode | Start Time |
|------|------------|
| College Mode | 8:00 AM |
| Home Mode | 5:00 PM |

Both schedules and wallpapers are customizable.

## Tech Stack

- Python
- Tkinter
- Pillow
- Pystray
- Windows API (ctypes)
- PyInstaller
- Unittest

## Architecture

See [WallTime architecture](docs/architecture.md) for the process design, scheduling logic, local configuration and Windows integration.

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/tamannadas24/WallTime.git
cd WallTime
```

### 2. Create a virtual environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```powershell
python -m pip install -r requirements.txt
```

### 4. Configure wallpapers

Replace the example paths with your own images.

```powershell
python run_daemon.pyw --setup "C:\Wallpapers\college.jpg" "C:\Wallpapers\home.jpg"
```

### 5. Launch WallTime

```powershell
python main.py
```

### Optional Windows build

From the project folder on Windows, with the virtual environment and dependencies installed, close the dashboard and quit WallTime from its tray menu. Run:

```powershell
.\Stage4\Build.cmd
```

The build runs tests, packages the application and creates a desktop shortcut. See [build instructions](Stage4/Readme.txt) for details. Keep the generated application folder together.

## Testing

The project includes 34 automated tests covering scheduling,
configuration management, image validation and application behaviour.

```powershell
python -m unittest discover -s tests -v
```

## System Requirements

- Windows 11 (tested)
- Python 3.13 (tested)

## Author

**Tamanna Das**

[GitHub](https://github.com/tamannadas24)
