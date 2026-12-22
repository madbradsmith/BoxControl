# BoxControl — Your Designated Driver

> **It's 3:00 AM, you're running on pure dopamine, spinning up 30 local servers with AI agents, and waking up with zero idea which port anything lives on.**  
> **BoxControl** is a free, zero-dependency, open-source visual control board for your local box — so you can wake up tomorrow, tuck your shirt in, and know exactly what's running on your machine.

![BoxControl — Literal ATX Motherboard (Emerald & Gold)](assets/BoxControl_Motherboard_Emerald.png)

### Watch the Demo (CornerVault Drop #2)

[![Watch BoxControl — Your Designated Driver on YouTube Shorts](https://img.youtube.com/vi/qYDj5HTOMDc/hqdefault.jpg)](https://youtube.com/shorts/qYDj5HTOMDc)

👉 **[Watch on YouTube Shorts](https://youtube.com/shorts/qYDj5HTOMDc)**

---

## Quick Start (Zero Dependencies — Pure Python Standard Library)

```bash
git clone https://github.com/madbradsmith/BoxControl.git
cd BoxControl
python server.py
```

Open **`http://127.0.0.1:9999`** in your browser.  
*(Optional: install `psutil` for richer per-process CPU/uptime stats, or run 100% dependency-free out of the box.)*

- **ATX Motherboard View**: `http://127.0.0.1:9999/`
- **1-Click Modular Deck**: `http://127.0.0.1:9999/deck`
- **Windows Auto-Start + Desktop Shortcut**: `python install_and_launch.py`

---

## Two Views, Three Solder-Mask Finishes

Toggle between the **Literal Interactive ATX Motherboard** (`/`) and the **1-Click Modular Deck** (`/deck`) anytime — and switch solder-mask finishes on the fly (**Emerald & Gold**, **Stealth Matte Black**, **IBM Cobalt**).

![BoxControl — IBM Cobalt Finish](assets/BoxControl_Motherboard_Cobalt.png)

![BoxControl — 1-Click Modular Deck](assets/BoxControl_Modular_Deck.png)

---

## What It Actually Does

- **Live Bus / Port Radar (`/api/scan`)**: Auto-discovers unregistered local TCP servers already listening on your machine so rogue 3:00 AM agent processes can't hide.
- **Port-Conflict Detection**: Instantly flags when two local apps are fighting over the same port number.
- **1-Click Start / Stop / Restart + Live Logs**: Boot or kill any registered local server directly from its PCIe slot and tail its log file without hunting through terminal tabs.
- **M.2 NVMe Project Map**: Organize your local repos into clean operational buckets (`REVENUE_NOW`, `ACTIVE_BUILD`, `STUDIO_OPS`, `CLIENT_AND_GIFT`, `COLD_VAULT`) and open folders with one click.
- **Persistent Custom Layout (`/api/layout`)**: Reorder, toggle, or resize modules — saved cleanly to local `layout.json`.
- **Host Silicon Telemetry**: Real-time CPU, RAM, Disk, and NVIDIA GPU/VRAM stats right in the CPU socket header.

---

## Customize It (It's Yours)

BoxControl stores all local config in 3 plain JSON files right next to `server.py`:
- `servers.json` — your local servers, ports, working directories, and launch commands
- `projects.json` — your local project folders and operational buckets
- `layout.json` — your active view (`deck` / `tabs`), theme (`emerald` / `stealth` / `cobalt`), and module order

Fork it, tweak it, point your agents at it, and make it yours.

---

## Built By

**Bradley "MadBrad" Smith** & his agents · [CornerVault](https://cornervault.developumaiengine.com)  
Licensed under the [MIT License](LICENSE).
