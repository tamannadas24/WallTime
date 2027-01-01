WallTime 1.0.0   |   Tamanna Das
Your desktop, in its own time.

BUILD ON WINDOWS
Extract Stage4 beside core, system, tests and .venv. Leave these in place.
If the old Start at sign-in toggle is on, turn it off first. Close the
dashboard and choose Quit WallTime from the tray. Double-click Build.cmd.
The build uses your existing .venv, installs PyInstaller from pip and runs
your project tests in a temporary copy. No admin privileges are needed.
Keep the build window open. A failed build won't replace the original app.

OPEN
Use the new desktop shortcut. On the first build the program lives in
Stage4\dist\WallTime\WallTime.exe. Subsequent builds use dated folders
and shortcuts if necessary. Keep the entire output folder together.
Use the shortcut for this version, not the old Open WallTime.cmd.
No Python installation is required to run the built folder on a compatible
Windows PC. It is unsigned. It shares your existing local settings with
the previous version. Your personal wallpapers stay in Downloads.
Settings (gear) includes Appearance and About. Ctrl+D changes theme.

CHECK BEFORE RELYING ON IT
1. Open twice. Expect one dashboard and one tray icon. Close the dashboard.
   From the tray open it again and confirm Settings shows your name.
2. Apply College and Home. Resume now. For a quick automatic test, set
   the opposite mode to start two minutes ahead. Close the dashboard and
   check the desktop. Repeat across sleep. Reset defaults and Save times.
3. Start at sign-in is opt-in. Enable it in this build, then sign out and
   back in after saving your work. Check the tray and the desktop. An old
   wallpaper can be visible briefly while starting or waking. If a previous
   startup entry exists, disable it from the matching older build first.
4. Run Performance.cmd with the dashboard open and then closed. It measures
   each WallTime process for 10 seconds. The tray remains after closing.
5. For rollback, turn off Start at sign-in in this version, close it and
   quit the tray. Use the original project launcher. Disable startup before
   moving or deleting the build. Recreate any shortcut if you move it.

This is a local build kit. For public releases review dependency licenses,
include required notices and test on a clean Windows PC before publishing.
