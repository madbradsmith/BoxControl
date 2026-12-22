from __future__ import annotations

import datetime
import json
import os
import socket
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

HOST = "127.0.0.1"
PORT = 9999
_CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
STARTED_AT = time.time()
BASE_DIR = Path(__file__).resolve().parent
SERVERS_FILE = BASE_DIR / "servers.json"
PROJECTS_FILE = BASE_DIR / "projects.json"
LAYOUT_FILE = BASE_DIR / "layout.json"
_REGISTRY_LOCK = threading.Lock()

DEFAULT_LAYOUT: dict[str, Any] = {
    "view": "deck",
    "theme": "emerald",
    "title": "BoxControl",
    "tagline": "Your Designated Driver",
    "modules": [
        {"id": "telemetry", "title": "SOCKET LGA-01 · Box Telemetry", "enabled": True, "span": "full"},
        {"id": "servers", "title": "IC / PCIe SLOTS · Port & Server Radar", "enabled": True, "span": "full"},
        {"id": "projects", "title": "M.2 NVMe BAYS · Project Map", "enabled": True, "span": "full"},
        {"id": "fleet", "title": "REAR I/O BANK · Beacon & Site Monitor", "enabled": True, "span": "half"},
        {"id": "boxlink", "title": "M.2 KEY-E · BoxLink Wireless Header", "enabled": True, "span": "half"},
    ],
}

VALID_BUCKETS = ["REVENUE_NOW", "ACTIVE_BUILD", "STUDIO_OPS", "CLIENT_AND_GIFT", "COLD_VAULT"]

DEFAULT_SERVERS: list[dict[str, Any]] = [
    {
        "id": "example_web_app",
        "name": "Example Local App",
        "subtitle": "Sample slot — click + Add Server or Probe Live Ports to discover your local servers",
        "group": "CORE",
        "port": 3000,
        "url": "http://127.0.0.1:3000/",
        "cwd": str(BASE_DIR),
        "cmd": ["python", "-m", "http.server", "3000"],
        "log_file": str(BASE_DIR / "example_web_app.log"),
    },
]


def _save_json_atomic(path: Path, data: Any) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _load_servers() -> list[dict[str, Any]]:
    with _REGISTRY_LOCK:
        if SERVERS_FILE.exists():
            try:
                data = json.loads(SERVERS_FILE.read_text(encoding="utf-8"))
                if isinstance(data, list) and data:
                    return data
            except Exception:
                pass
        _save_json_atomic(SERVERS_FILE, DEFAULT_SERVERS)
        return list(DEFAULT_SERVERS)


def _load_projects() -> list[dict[str, Any]]:
    with _REGISTRY_LOCK:
        if PROJECTS_FILE.exists():
            try:
                data = json.loads(PROJECTS_FILE.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    return data
            except Exception:
                pass
        _save_json_atomic(PROJECTS_FILE, [])
        return []


def _load_layout() -> dict[str, Any]:
    with _REGISTRY_LOCK:
        if LAYOUT_FILE.exists():
            try:
                data = json.loads(LAYOUT_FILE.read_text(encoding="utf-8"))
                if isinstance(data, dict) and isinstance(data.get("modules"), list):
                    return data
            except Exception:
                pass
        _save_json_atomic(LAYOUT_FILE, DEFAULT_LAYOUT)
        return json.loads(json.dumps(DEFAULT_LAYOUT))


def _save_layout(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict) or not isinstance(payload.get("modules"), list):
        raise ValueError("Invalid layout payload")
    cleaned = {
        "view": payload.get("view") if payload.get("view") in ("deck", "tabs") else "deck",
        "theme": payload.get("theme") if payload.get("theme") in ("emerald", "stealth", "cobalt") else "emerald",
        "title": str(payload.get("title") or "BoxControl")[:40],
        "tagline": str(payload.get("tagline") or "Your Designated Driver")[:60],
        "modules": [
            {
                "id": str(m.get("id") or ""),
                "title": str(m.get("title") or m.get("id") or ""),
                "enabled": bool(m.get("enabled", True)),
                "span": "half" if m.get("span") == "half" else "full",
            }
            for m in payload["modules"]
            if isinstance(m, dict) and m.get("id")
        ],
    }
    with _REGISTRY_LOCK:
        _save_json_atomic(LAYOUT_FILE, cleaned)
    return {"ok": True, "layout": cleaned}


def _scan_unregistered_ports() -> dict[str, Any]:
    servers = _load_servers()
    known_ports = {int(s["port"]) for s in servers}
    known_ports.add(PORT)
    pids_map = _listening_pids_map()
    ignore_ports = {135, 139, 445, 5040, 5357, 7680}
    tasklist_map: dict[int, float] | None = None
    try:
        import psutil  # type: ignore  # noqa: F401
    except Exception:
        tasklist_map = _tasklist_ram_map()
    discovered = []
    for port, pids in sorted(pids_map.items()):
        if port in known_ports or port in ignore_ports or port < 1024 or port > 49151:
            continue
        stats = _proc_stats(pids, tasklist_map=tasklist_map)
        discovered.append({
            "port": port,
            "pids": pids,
            "proc_name": stats.get("proc_name") or "listening",
            "ram_mb": stats.get("ram_mb", 0.0),
        })
    return {"ok": True, "count": len(discovered), "ports": discovered}


def _port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.08):
            return True
    except OSError:
        return False


def _listening_pids_map() -> dict[int, list[int]]:
    port_pids: dict[int, set[int]] = {}
    if os.name == "nt":
        try:
            out = subprocess.check_output(
                ["netstat", "-ano", "-p", "TCP"],
                text=True,
                stderr=subprocess.DEVNULL,
                creationflags=_CREATE_NO_WINDOW,
                timeout=3,
            )
            for line in out.splitlines():
                parts = line.split()
                if len(parts) >= 5 and parts[3].upper() == "LISTENING":
                    local = parts[1]
                    if ":" in local:
                        try:
                            p = int(local.rsplit(":", 1)[1])
                            pid = int(parts[4])
                            if pid > 0:
                                port_pids.setdefault(p, set()).add(pid)
                        except ValueError:
                            pass
        except Exception:
            pass
    return {p: sorted(s) for p, s in port_pids.items()}


def _tasklist_ram_map() -> dict[int, float]:
    ram_mb_map: dict[int, float] = {}
    if os.name != "nt":
        return ram_mb_map
    try:
        out = subprocess.check_output(
            ["tasklist", "/FO", "CSV", "/NH"],
            text=True,
            stderr=subprocess.DEVNULL,
            creationflags=_CREATE_NO_WINDOW,
            timeout=3,
        )
        for row in out.splitlines():
            cols = [c.strip('"') for c in row.split('","')]
            if len(cols) >= 5:
                try:
                    pid = int(cols[1])
                except ValueError:
                    continue
                digits = "".join(ch for ch in cols[4] if ch.isdigit())
                if digits:
                    ram_mb_map[pid] = round(int(digits) / 1024.0, 1)
    except Exception:
        pass
    return ram_mb_map


def _proc_stats(pids: list[int], tasklist_map: dict[int, float] | None = None) -> dict[str, Any]:
    if not pids:
        return {"ram_mb": 0.0, "cpu_pct": 0.0, "uptime_s": 0, "proc_name": ""}
    try:
        import psutil  # type: ignore

        ram_b = 0
        cpu = 0.0
        oldest = None
        pname = ""
        for pid in pids:
            try:
                p = psutil.Process(pid)
                ram_b += p.memory_info().rss
                cpu += p.cpu_percent(interval=0.0)
                ct = p.create_time()
                if oldest is None or ct < oldest:
                    oldest = ct
                if not pname:
                    pname = p.name()
            except Exception:
                pass
        uptime_s = int(time.time() - oldest) if oldest else 0
        return {
            "ram_mb": round(ram_b / (1024 * 1024), 1),
            "cpu_pct": round(cpu, 1),
            "uptime_s": max(0, uptime_s),
            "proc_name": pname,
        }
    except Exception:
        ram_map = tasklist_map if tasklist_map is not None else _tasklist_ram_map()
        total_mb = sum(ram_map.get(pid, 0.0) for pid in pids)
        return {"ram_mb": round(total_mb, 1), "cpu_pct": 0.0, "uptime_s": 0, "proc_name": ""}


def _host_telemetry() -> dict[str, Any]:
    info: dict[str, Any] = {
        "cpu_pct": None,
        "ram_used_gb": None,
        "ram_total_gb": None,
        "ram_pct": None,
        "disk_free_gb": None,
        "gpu_name": None,
        "gpu_util_pct": None,
        "vram_used_mb": None,
        "vram_total_mb": None,
        "watchdog_uptime_s": int(time.time() - STARTED_AT),
        "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
    }
    try:
        import psutil  # type: ignore

        info["cpu_pct"] = round(psutil.cpu_percent(interval=0.05), 1)
        vm = psutil.virtual_memory()
        info["ram_used_gb"] = round(vm.used / (1024**3), 1)
        info["ram_total_gb"] = round(vm.total / (1024**3), 1)
        info["ram_pct"] = round(vm.percent, 1)
        du = psutil.disk_usage(str(Path.cwd().anchor or "/"))
        info["disk_free_gb"] = round(du.free / (1024**3), 1)
    except Exception:
        try:
            import shutil

            info["disk_free_gb"] = round(shutil.disk_usage(str(Path.cwd().anchor or "/")).free / (1024**3), 1)
        except Exception:
            pass
        if os.name == "nt":
            try:
                import ctypes

                class _MEMORYSTATUSEX(ctypes.Structure):
                    _fields_ = [
                        ("dwLength", ctypes.c_ulong),
                        ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                    ]

                ms = _MEMORYSTATUSEX()
                ms.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
                if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):
                    tot = ms.ullTotalPhys / (1024**3)
                    used = (ms.ullTotalPhys - ms.ullAvailPhys) / (1024**3)
                    info["ram_total_gb"] = round(tot, 1)
                    info["ram_used_gb"] = round(used, 1)
                    info["ram_pct"] = float(ms.dwMemoryLoad)
            except Exception:
                pass
            try:
                class _FILETIME(ctypes.Structure):
                    _fields_ = [("dwLowDateTime", ctypes.c_uint32), ("dwHighDateTime", ctypes.c_uint32)]

                def _ft_int(ft: _FILETIME) -> int:
                    return (ft.dwHighDateTime << 32) | ft.dwLowDateTime

                i1, k1, u1 = _FILETIME(), _FILETIME(), _FILETIME()
                ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(i1), ctypes.byref(k1), ctypes.byref(u1))
                time.sleep(0.08)
                i2, k2, u2 = _FILETIME(), _FILETIME(), _FILETIME()
                ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(i2), ctypes.byref(k2), ctypes.byref(u2))
                idle = _ft_int(i2) - _ft_int(i1)
                tot = (_ft_int(k2) - _ft_int(k1)) + (_ft_int(u2) - _ft_int(u1))
                if tot > 0:
                    info["cpu_pct"] = round((1.0 - (idle / tot)) * 100.0, 1)
            except Exception:
                pass

    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=name,utilization.gpu,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            stderr=subprocess.DEVNULL,
            creationflags=_CREATE_NO_WINDOW,
            timeout=1.5,
        ).strip()
        if out:
            first = [x.strip() for x in out.splitlines()[0].split(",")]
            if len(first) >= 4:
                info["gpu_name"] = first[0]
                info["gpu_util_pct"] = float(first[1])
                info["vram_used_mb"] = int(float(first[2]))
                info["vram_total_mb"] = int(float(first[3]))
    except Exception:
        pass
    return info


def _read_log_tail(log_path: str, lines: int = 80) -> dict[str, Any]:
    p = Path(log_path)
    if not p.exists():
        return {"exists": False, "size_kb": 0, "mtime": "", "tail": "(log file not created yet)"}
    try:
        st = p.stat()
        raw = p.read_text(encoding="utf-8", errors="replace").splitlines()
        return {
            "exists": True,
            "size_kb": round(st.st_size / 1024.0, 1),
            "mtime": datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
            "tail": "\n".join(raw[-lines:]) if raw else "(log file empty)",
        }
    except Exception as e:
        return {"exists": True, "size_kb": 0, "mtime": "", "tail": f"Error reading log: {e}"}


def _stop_server(cfg: dict[str, Any]) -> dict[str, Any]:
    pids = _listening_pids_map().get(cfg["port"], [])
    killed = []
    for pid in pids:
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=_CREATE_NO_WINDOW,
                timeout=4,
            )
            killed.append(pid)
        except Exception:
            pass
    time.sleep(0.4)
    return {"ok": True, "action": "stop", "id": cfg["id"], "killed_pids": killed, "up": _port_open(cfg["port"])}


def _start_server(cfg: dict[str, Any]) -> dict[str, Any]:
    if _port_open(cfg["port"]):
        return {"ok": True, "action": "start", "id": cfg["id"], "note": "already running", "up": True}
    cwd = cfg["cwd"]
    if not os.path.isdir(cwd):
        return {"ok": False, "action": "start", "id": cfg["id"], "error": f"Missing directory: {cwd}"}
    log_path = Path(cfg["log_file"])
    log_path.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env.update(cfg.get("env_extra") or {})
    lf = open(log_path, "ab")
    lf.write(f"\n--- [BoxControl START {datetime.datetime.now().isoformat(timespec='seconds')}] ---\n".encode("utf-8"))
    lf.flush()
    try:
        proc = subprocess.Popen(
            cfg["cmd"],
            cwd=cwd,
            env=env,
            stdout=lf,
            stderr=subprocess.STDOUT,
            creationflags=_CREATE_NO_WINDOW,
            close_fds=False,
        )
    except Exception as e:
        lf.close()
        return {"ok": False, "action": "start", "id": cfg["id"], "error": str(e)}

    up = False
    for _ in range(16):
        if _port_open(cfg["port"]):
            up = True
            break
        time.sleep(0.25)
    return {"ok": True, "action": "start", "id": cfg["id"], "spawned_pid": proc.pid, "up": up}


def _fetch_beacon_fleet() -> dict[str, Any]:
    try:
        with urllib.request.urlopen("http://127.0.0.1:8796/api/fleet", timeout=2) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        return {"ok": False, "error": str(e), "targets": []}


def _compute_port_conflicts(servers: list[dict[str, Any]]) -> dict[int, list[dict[str, str]]]:
    by_port: dict[int, list[dict[str, str]]] = {}
    for cfg in servers:
        if cfg.get("role") == "bundle":
            continue
        p = int(cfg["port"])
        by_port.setdefault(p, []).append({"id": cfg["id"], "name": cfg["name"]})
    return {p: entries for p, entries in by_port.items() if len(entries) > 1}


def _snapshot_all() -> dict[str, Any]:
    servers = _load_servers()
    pids_map = _listening_pids_map()
    conflicts_map = _compute_port_conflicts(servers)
    tasklist_map: dict[int, float] | None = None
    try:
        import psutil  # type: ignore  # noqa: F401
    except Exception:
        tasklist_map = _tasklist_ram_map()
    items = []
    up_count = 0
    for cfg in servers:
        port = int(cfg["port"])
        pids = pids_map.get(port, [])
        up = bool(pids) or _port_open(port)
        if up:
            up_count += 1
        stats = _proc_stats(pids, tasklist_map=tasklist_map)
        lp = Path(cfg["log_file"])
        log_size_kb = round(lp.stat().st_size / 1024.0, 1) if lp.exists() else 0.0
        conflict_peers = [
            e["name"] for e in conflicts_map.get(port, []) if e["id"] != cfg["id"]
        ]
        items.append({
            "id": cfg["id"],
            "name": cfg["name"],
            "subtitle": cfg.get("subtitle", ""),
            "group": cfg.get("group", "TOOLS"),
            "role": cfg.get("role", "service"),
            "port": port,
            "url": cfg["url"],
            "cwd": cfg["cwd"],
            "cmd_str": " ".join(cfg["cmd"]),
            "log_file": cfg["log_file"],
            "log_size_kb": log_size_kb,
            "up": up,
            "pids": pids,
            "ram_mb": stats["ram_mb"],
            "cpu_pct": stats["cpu_pct"],
            "uptime_s": stats["uptime_s"],
            "port_conflict": bool(conflict_peers) and cfg.get("role") != "bundle",
            "port_conflict_with": conflict_peers,
        })
    conflicts_summary = [
        {"port": p, "servers": [e["name"] for e in entries]}
        for p, entries in sorted(conflicts_map.items())
    ]
    return {
        "host": _host_telemetry(),
        "summary": {"up": up_count, "total": len(servers)},
        "conflicts": conflicts_summary,
        "servers": items,
    }


def _projects_payload() -> dict[str, Any]:
    projects = _load_projects()
    counts = {b: 0 for b in VALID_BUCKETS}
    for p in projects:
        b = p.get("bucket", "ACTIVE_BUILD")
        counts[b] = counts.get(b, 0) + 1
    return {
        "ok": True,
        "buckets": VALID_BUCKETS,
        "counts": counts,
        "total": len(projects),
        "projects": projects,
    }


def _upsert_project(payload: dict[str, Any]) -> dict[str, Any]:
    pid = str(payload.get("id") or "").strip()
    name = str(payload.get("name") or "").strip()
    if not name and not pid:
        raise ValueError("Project name or id is required")
    if not pid:
        pid = "".join(ch if ch.isalnum() else "_" for ch in name.lower()).strip("_")[:48] or f"proj_{int(time.time())}"
    bucket = str(payload.get("bucket") or "ACTIVE_BUILD").strip().upper()
    if bucket not in VALID_BUCKETS:
        raise ValueError(f"Invalid bucket: {bucket}")
    now_iso = datetime.datetime.now().isoformat(timespec="seconds")
    with _REGISTRY_LOCK:
        projects = json.loads(PROJECTS_FILE.read_text(encoding="utf-8")) if PROJECTS_FILE.exists() else []
        existing = next((x for x in projects if x.get("id") == pid), None)
        record = {
            "id": pid,
            "name": name or (existing.get("name") if existing else pid),
            "bucket": bucket,
            "live_url": str(payload.get("live_url", existing.get("live_url", "") if existing else "")).strip(),
            "local_path": str(payload.get("local_path", existing.get("local_path", "") if existing else "")).strip(),
            "server_id": str(payload.get("server_id", existing.get("server_id", "") if existing else "")).strip(),
            "next_action": str(payload.get("next_action", existing.get("next_action", "") if existing else "")).strip(),
            "updated_at": now_iso,
        }
        if existing is not None:
            idx = projects.index(existing)
            projects[idx] = record
        else:
            projects.insert(0, record)
        _save_json_atomic(PROJECTS_FILE, projects)
    return {"ok": True, "project": record, "total": len(projects)}


def _move_project(payload: dict[str, Any]) -> dict[str, Any]:
    pid = str(payload.get("id") or "").strip()
    bucket = str(payload.get("bucket") or "").strip().upper()
    if bucket not in VALID_BUCKETS:
        raise ValueError(f"Invalid bucket: {bucket}")
    now_iso = datetime.datetime.now().isoformat(timespec="seconds")
    with _REGISTRY_LOCK:
        projects = json.loads(PROJECTS_FILE.read_text(encoding="utf-8")) if PROJECTS_FILE.exists() else []
        target = next((x for x in projects if x.get("id") == pid), None)
        if target is None:
            raise KeyError(f"Unknown project: {pid}")
        target["bucket"] = bucket
        target["updated_at"] = now_iso
        _save_json_atomic(PROJECTS_FILE, projects)
    return {"ok": True, "project": target}


def _delete_project(payload: dict[str, Any]) -> dict[str, Any]:
    pid = str(payload.get("id") or "").strip()
    with _REGISTRY_LOCK:
        projects = json.loads(PROJECTS_FILE.read_text(encoding="utf-8")) if PROJECTS_FILE.exists() else []
        new_list = [x for x in projects if x.get("id") != pid]
        if len(new_list) == len(projects):
            raise KeyError(f"Unknown project: {pid}")
        _save_json_atomic(PROJECTS_FILE, new_list)
    return {"ok": True, "deleted": pid, "total": len(new_list)}


def _upsert_server(payload: dict[str, Any]) -> dict[str, Any]:
    sid = str(payload.get("id") or "").strip()
    name = str(payload.get("name") or "").strip()
    cwd = str(payload.get("cwd") or "").strip()
    port_raw = payload.get("port")
    if not name or not cwd or not port_raw:
        raise ValueError("name, port, and cwd are required")
    port = int(port_raw)
    if not sid:
        sid = "".join(ch if ch.isalnum() else "_" for ch in name.lower()).strip("_")[:48]
    cmd = payload.get("cmd")
    if isinstance(cmd, str):
        import shlex
        cmd = shlex.split(cmd, posix=False)
    if not isinstance(cmd, list) or not cmd:
        raise ValueError("cmd must be a non-empty list or command string")
    record = {
        "id": sid,
        "name": name,
        "subtitle": str(payload.get("subtitle") or "").strip(),
        "group": str(payload.get("group") or "TOOLS").strip().upper(),
        "port": port,
        "url": str(payload.get("url") or f"http://127.0.0.1:{port}/").strip(),
        "cwd": cwd,
        "cmd": [str(x) for x in cmd],
        "log_file": str(payload.get("log_file") or str(Path(cwd) / f"{sid}.log")).strip(),
    }
    if isinstance(payload.get("env_extra"), dict) and payload["env_extra"]:
        record["env_extra"] = {str(k): str(v) for k, v in payload["env_extra"].items()}
    with _REGISTRY_LOCK:
        servers = json.loads(SERVERS_FILE.read_text(encoding="utf-8")) if SERVERS_FILE.exists() else list(DEFAULT_SERVERS)
        idx = next((i for i, s in enumerate(servers) if s.get("id") == sid), None)
        if idx is not None:
            servers[idx] = record
        else:
            servers.append(record)
        _save_json_atomic(SERVERS_FILE, servers)
    return {"ok": True, "server": record, "total": len(servers)}


def _open_folder(path_str: str) -> dict[str, Any]:
    p_str = (path_str or "").strip()
    if not p_str:
        raise ValueError("path is required")
    p = Path(p_str)
    if not p.exists():
        raise FileNotFoundError(f"Path not found: {p_str}")
    target = p if p.is_dir() else p.parent
    if os.name == "nt":
        os.startfile(str(target))
    else:
        subprocess.Popen(["xdg-open", str(target)])
    return {"ok": True, "opened": str(target)}


def _load_html_ui() -> str:
    html_path = BASE_DIR / "index.html"
    if html_path.exists():
        return html_path.read_text(encoding="utf-8")
    return "<!doctype html><html><body><h1>BoxControl</h1><p>Place index.html next to server.py</p></body></html>"


class BoxControlHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8"))
        return data if isinstance(data, dict) else {}

    def _send_json(self, obj: Any, code: int = 200) -> None:
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        if path in ("/", "/index.html"):
            raw = _load_html_ui().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        if path in ("/deck", "/deck.html"):
            dp = BASE_DIR / "deck.html"
            raw = (dp.read_text(encoding="utf-8") if dp.exists() else _load_html_ui()).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        if path == "/api/status":
            self._send_json(_snapshot_all())
            return
        if path == "/api/fleet":
            self._send_json(_fetch_beacon_fleet())
            return
        if path == "/api/projects":
            self._send_json(_projects_payload())
            return
        if path == "/api/layout":
            self._send_json({"ok": True, "layout": _load_layout()})
            return
        if path == "/api/scan":
            self._send_json(_scan_unregistered_ports())
            return
        if path.startswith("/api/server/") and path.endswith("/logs"):
            parts = path.strip("/").split("/")
            if len(parts) == 4:
                sid = parts[2]
                cfg = next((s for s in _load_servers() if s["id"] == sid), None)
                if not cfg:
                    self._send_json({"error": "unknown server"}, 404)
                    return
                self._send_json(_read_log_tail(cfg["log_file"], lines=80))
                return
        self._send_json({"error": "not found"}, 404)

    def do_POST(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/bulk/start_all":
            servers = _load_servers()
            results = [_start_server(s) for s in servers if not _port_open(int(s["port"]))]
            self._send_json({"ok": True, "started": results})
            return
        if path == "/api/layout":
            try:
                body = self._read_json_body()
                self._send_json(_save_layout(body))
            except Exception as e:
                self._send_json({"ok": False, "error": str(e)}, 400)
            return
        if path == "/api/servers/upsert":
            try:
                body = self._read_json_body()
                self._send_json(_upsert_server(body))
            except Exception as e:
                self._send_json({"ok": False, "error": str(e)}, 400)
            return
        if path == "/api/projects/upsert":
            try:
                body = self._read_json_body()
                self._send_json(_upsert_project(body))
            except Exception as e:
                self._send_json({"ok": False, "error": str(e)}, 400)
            return
        if path == "/api/projects/move":
            try:
                body = self._read_json_body()
                self._send_json(_move_project(body))
            except KeyError as e:
                self._send_json({"ok": False, "error": str(e)}, 404)
            except Exception as e:
                self._send_json({"ok": False, "error": str(e)}, 400)
            return
        if path == "/api/projects/delete":
            try:
                body = self._read_json_body()
                self._send_json(_delete_project(body))
            except KeyError as e:
                self._send_json({"ok": False, "error": str(e)}, 404)
            except Exception as e:
                self._send_json({"ok": False, "error": str(e)}, 400)
            return
        if path == "/api/projects/open_folder":
            try:
                body = self._read_json_body()
                self._send_json(_open_folder(str(body.get("path") or "")))
            except FileNotFoundError as e:
                self._send_json({"ok": False, "error": str(e)}, 404)
            except Exception as e:
                self._send_json({"ok": False, "error": str(e)}, 400)
            return
        if path.startswith("/api/server/"):
            parts = path.strip("/").split("/")
            if len(parts) == 4:
                sid, action = parts[2], parts[3]
                cfg = next((s for s in _load_servers() if s["id"] == sid), None)
                if not cfg:
                    self._send_json({"error": "unknown server"}, 404)
                    return
                if action == "start":
                    self._send_json(_start_server(cfg))
                    return
                if action == "stop":
                    self._send_json(_stop_server(cfg))
                    return
                if action == "restart":
                    _stop_server(cfg)
                    self._send_json(_start_server(cfg))
                    return
        self._send_json({"error": "not found"}, 404)


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), BoxControlHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
