# 🕒 WallTime

**Your desktop, in its own time.**

WallTime is a lightweight Windows desktop application that automatically switches wallpapers according to your daily schedule.

Designed for people who want different desktop environments for studying, working and relaxing.

## Dashboard

![WallTime dashboard in dark mode with College and Home wallpaper previews](docs/dashboard.webp)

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

## Testing

The project includes 34 automated tests covering scheduling,
configuration management, image validation and application behaviour.

```powershell
python -m unittest discover -s tests -v
```

## System Requirements

- Windows 11 (tested)
- Python 3.13 (tested)

## Roadmap

- [ ] Multiple custom wallpaper modes
- [ ] Wallpaper folder rotation
- [ ] Multi-monitor support
- [ ] Downloadable Windows installer

## Author

**Tamanna Das**

[GitHub](https://github.com/tamannadas24)

---

WallTime v1.0.0
