import os
import subprocess, sys
from pathlib import Path
from queue import Queue
from threading import Thread
from ui.clock import clock
from pystray import Icon, Menu, MenuItem as Item


def run(controller, log):
    commands = Queue()
    picture = clock(64)

    def button(text, action):
        return Item(text, lambda icon, item: commands.put(action))

    def dashboard(icon, item):
        root = Path(__file__).resolve().parents[1]
        if getattr(sys, 'frozen', False):
            subprocess.Popen([sys.executable], cwd=Path(sys.executable).parent)
        else:
            subprocess.Popen([str(Path(sys.executable).with_name("pythonw.exe")), str(root / "main.py")], cwd=root)

    def quit_app(icon, item):
        commands.put('quit')
        icon.stop()

    icon = Icon('WallTime', picture, 'WallTime', Menu(
        Item(lambda item: icon.title, lambda: None, enabled=False),
        Item("Open dashboard", dashboard, default=True),
        Menu.SEPARATOR,
        button('Apply College', 'college'), button('Apply Home', 'home'),
        Menu.SEPARATOR,
        button('Pause for 30 minutes', 'pause'),
        button('Resume schedule now', 'resume'),
        button('Disable automatic switching', 'disable'),
        Menu.SEPARATOR,
        Item('Start at sign-in', lambda icon, item: commands.put('startup'),
             checked=lambda item: controller.startup.enabled()),
        Item('Open log', lambda icon, item: os.startfile(str(log))),
        Item('Quit WallTime', quit_app)
    ))

    def show(status):
        icon.title = 'WallTime | ' + status
        icon.update_menu()

    worker = Thread(target=controller.run, args=(commands, show))

    def ready(icon):
        icon.visible = True
        worker.start()

    try:
        icon.run(ready)
    finally:
        commands.put('quit')
        if worker.is_alive():
            worker.join()
