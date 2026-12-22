import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent
SRV = BASE / "server.py"

pyw = Path(sys.executable).with_name("pythonw.exe")
exe = str(pyw if pyw.exists() else Path(sys.executable))

def is_up() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", 9999), timeout=0.3):
            return True
    except OSError:
        return False

if not is_up():
    subprocess.Popen(
        [exe, str(SRV)],
        cwd=str(BASE),
        creationflags=0x08000000,
    )
    for _ in range(15):
        if is_up():
            break
        time.sleep(0.2)

data = json.loads(urllib.request.urlopen("http://127.0.0.1:9999/api/status", timeout=3).read().decode())
print("BOXCONTROL_LIVE:", data["summary"])
print("HOST:", data["host"])
for s in data["servers"]:
    print(f"  - {s['name']} (:{s['port']}): {'ONLINE' if s['up'] else 'OFFLINE'} pids={s['pids']} ram={s['ram_mb']}MB")

desk = Path.home() / "Desktop" / "BoxControl Server Watchdog.url"
desk.write_text("[InternetShortcut]\nURL=http://127.0.0.1:9999\n", encoding="utf-8")

startup = Path(os.environ["APPDATA"]) / r"Microsoft\Windows\Start Menu\Programs\Startup" / "BoxControl_Watchdog.vbs"
vbs = f'Set WshShell = CreateObject("WScript.Shell")\nWshShell.Run """{exe}"" ""{SRV}""", 0, False\n'
startup.write_text(vbs, encoding="utf-8")

print("DESKTOP_SHORTCUT:", desk)
print("STARTUP_AUTOSTART:", startup)
