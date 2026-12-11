<div align="center">

<img src="./assets/logo.png" alt="Ground Control Station Logo" width="150">

# Ground Control Station (GCS)

**Real-time aerial imagery, GPS telemetry management, and mission visualization for unmanned aerial operations.**

*Engineered by Murodov Narimonjon Muxtorovich · Provided by **MNM***

[![Release](https://img.shields.io/badge/Release-v1.0.2-238636?style=for-the-badge)](../../releases)
![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Ubuntu%20Linux-0f141c?style=for-the-badge)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Qt](https://img.shields.io/badge/GUI-PyQt5-41CD52?style=for-the-badge&logo=qt&logoColor=white)
![Domain](https://img.shields.io/badge/Domain-UAV%20Command%20%26%20Tactical%20GCS-1f6feb?style=for-the-badge)

[**Download**](../../releases) · [Quick Start](#-quick-start) · [How to Use](#-how-to-use) · [Network Setup](#-onboard-airunit-integration-edge-vision-pipeline) · [Troubleshooting](#-troubleshooting)

</div>

---

<p align="center">
  <img src="./assets/screenshot.png" alt="Ground Control Station main window" width="900">
  <br>
  <sub><i>Main window on Ubuntu receiving live detections (shown with simulated test data): detection log · zoomable image viewer · GPS telemetry panel</i></sub>
</p>

---

## 📑 Table of Contents

- [Overview & Problem Solved](#-overview--problem-solved)
- [Where It Can Be Used](#-where-it-can-be-used)
- [Key Capabilities](#-key-capabilities)
- [Quick Start](#-quick-start)
- [How to Use](#-how-to-use)
- [Onboard AirUnit Integration](#-onboard-airunit-integration-edge-vision-pipeline)
- [Datalink Protocol](#-datalink-protocol)
- [Standardized Mission Data Format](#-standardized-mission-data-format)
- [Running from Source](#-running-from-source)
- [Building the Installers](#-building-the-installers)
- [Troubleshooting](#-troubleshooting)
- [Project Structure](#-project-structure)
- [Changelog](#-changelog)

---

## 🎯 Overview & Problem Solved

During unmanned aerial vehicle (UAV) flights, operators often receive high-priority target imagery over wireless datalinks and must keep each frame paired with its exact GPS position, altitude, and heading. Downloading, matching, and plotting scattered image files and flight logs by hand wastes critical operational time.

**Ground Control Station (GCS)** solves this with a single standalone desktop application for **Windows** and **Ubuntu Linux**. It:

- captures incoming aerial imagery and telemetry **in real time**,
- **verifies payload integrity** with SHA-256 before anything is stored,
- organizes every flight into **timestamped mission sessions** in `Documents/GCS_MNM_Data`, and
- shows every detection with its **GPS coordinates, one click away from the map**.

No manual post-flight data sorting is needed.

---

## 🌍 Where It Can Be Used

| Use case | What GCS provides |
| :--- | :--- |
| 🚁 **Search & Rescue (SAR)** | Instant visual confirmation of missing persons or vehicles with exact GPS coordinates ready for ground teams. |
| 🛡️ **Aerial Surveillance & Perimeter Security** | Real-time target alerts and persistent session logs for restricted zones, borders, and critical infrastructure. |
| 🏗️ **Infrastructure & Industrial Inspection** | Geo-tagged aerial images of power lines, pipelines, solar farms, and construction sites. |
| 🌱 **Environmental & Agricultural Monitoring** | Organized, repeatable mission archives for wildlife, fire hotspots, or crop anomalies. |
| 🧪 **UAV Flight Testing & Research** | Evaluation of optical payloads, datalink reliability, and detection accuracy during live trials. |

---

## ✨ Key Capabilities

| | Capability | Details |
| :---: | :--- | :--- |
| 📡 | **Real-time image & telemetry reception** | Receives images with latitude, longitude, MSL/relative altitude, heading, GPS lock status, confidence, and timestamp over TCP. |
| 🔍 | **Interactive image inspection** | Zoom in/out, mouse-wheel zoom, drag to pan, and double-click to fit. |
| 🗺️ | **One-click map positioning** | Every capture links to its coordinates and opens directly in Google Maps. |
| 🔐 | **End-to-end data integrity** | SHA-256 verification of every image and telemetry file; corrupted transfers are rejected and re-requested. |
| 🗂️ | **Organized local storage** | Timestamped `session_YYYY-MM-DD_HH-MM-SS` folders in `Documents/GCS_MNM_Data`; past flights are never overwritten. |
| 🔄 | **Live sync & post-flight review** | The dashboard updates as detections arrive (*Auto-Display Latest*), and any previous session can be reviewed from the **Session** selector. |
| 🔌 | **Resilient datalink** | Survives radio drop-outs, air-unit reboots, and retransmissions without getting stuck (see [Changelog](#-changelog)). |
| 💻 | **Standalone cross-platform builds** | Native packages for **Windows (`.exe`)** and **Ubuntu Linux (`.deb`)**. No Python installation needed. |

---

## 🚀 Quick Start

### 🪟 Windows (10 / 11, 64-bit)

1. Download **`GroundControlStation_1.0.2_Setup.exe`** from [**Releases**](../../releases).
2. Run the installer and launch **GroundControlStation** from the Desktop or Start Menu.
3. If Windows Firewall asks, click **Allow access** so the air unit can connect on **TCP 5055**.

### 🐧 Ubuntu Linux (20.04+ · `x86_64`)

```bash
sudo apt install ./GroundControlStation_1.0.2_amd64.deb
```

Launch **GroundControlStation** from the application menu, or run:

```bash
/opt/GroundControlStation/GroundControlStation.bin
```

If the `ufw` firewall is enabled, open the datalink port once:

```bash
sudo ufw allow 5055/tcp
```

> **Upgrading from v1.0.0?** Install the new package over the old one. Your mission data in `Documents/GCS_MNM_Data` is kept.

---

## 🧭 How to Use

1. **Launch the station.** Open **GroundControlStation** on the ground computer that is on the same network as the airborne unit. The status badge in the top-right shows **`LISTENING ON PORT 5055`**.
2. **Connect the air unit.** When the transmitter connects, the badge changes to **`AIR UNIT LINKED (<ip>)`**.
3. **Receive live detections.** Each image (`<id>.jpg`) and its telemetry record (`<id>.txt`) appear in the **Detection Log** together with their GPS coordinates. With **Auto-Display Latest** enabled, the newest capture opens automatically.
4. **Inspect the target.**
   - **Zoom In (+)** / **Zoom Out (−)** or the mouse wheel to zoom
   - Drag to pan
   - Double-click or **Reset / Fit** to fit the image to the window
5. **Locate it on the map.** Click the coordinates or **OPEN LOCATION IN GOOGLE MAPS**.
6. **Review past missions.** Pick any earlier session from the **Session** drop-down. You don't need to restart the application.

---

## 🛰️ Onboard AirUnit Integration (Edge Vision Pipeline)

This Ground Control Station receives real-time target detections and geotagged telemetry from the companion **[Airborne Edge Vision & Telemetry System](https://github.com/narimonjonmurodov/uav-edge-vision)**, which runs on the aircraft's **NVIDIA Jetson AGX Orin**, over the **SIYI HM30 / MK32** wireless datalink (`192.168.144.0/24` subnet).

```mermaid
flowchart LR
    CAM["📷 SIYI ZR10<br/>192.168.144.25"] -- "RTSP 8554 / UDP 37260" --- JET
    JET["🧠 Jetson AGX Orin<br/>air_transmitter.py"] -- "TCP 5055<br/>JPG + TXT + SHA-256" --> LINK(("📶 SIYI HM30<br/>MK32 datalink"))
    LINK --> GCS["🖥️ Ground Control Station<br/>192.168.144.20:5055"]
    GCS -- "ACK:&lt;id&gt;:OK" --> LINK
    GCS --> DISK[("🗂️ Documents/<br/>GCS_MNM_Data")]
```

### Network & Port Configuration

1. **Ground station host:** Give the Ethernet adapter connected to the SIYI MK32 ground unit the static IP **`192.168.144.20`** (subnet mask `255.255.255.0`).
2. **Telemetry & image datalink (`TCP 5055`):** GCS listens on **`0.0.0.0:5055`**. The onboard `air_transmitter.py` daemon connects to **`192.168.144.20:5055`**, sends each `640×640` target crop (`N.jpg`) with its GPS metadata (`N.txt`), and clears onboard storage only after it receives a verified `ACK:<id>:OK`.
3. **SIYI ZR10 camera (`192.168.144.25`):** Stays reachable over the same bridge on **RTSP port `8554`** (`rtsp://192.168.144.25:8554/main.264`) for video and **UDP port `37260`** for gimbal and zoom control.

| Link | Source | Destination | Port | Transport |
| :--- | :--- | :--- | :---: | :--- |
| **Target crops & GPS telemetry** | Jetson AGX Orin (`air_transmitter.py`) | Ground station PC (`192.168.144.20`) | **`5055`** | TCP (SHA-256 framed) |
| **Live camera video** | SIYI ZR10 (`192.168.144.25`) | Jetson Orin / ground viewer | **`8554`** | RTSP / H.265 |
| **Gimbal & optical zoom control** | Jetson Orin / ground controller | SIYI ZR10 (`192.168.144.25`) | **`37260`** | UDP (SIYI CRC16 SDK) |

---

## 📦 Datalink Protocol

Each detection is sent as one frame over a persistent TCP connection:

```text
┌──────────────────────┬──────────────────────┬──────────────┬──────────────┐
│ 4 bytes, big-endian  │ header (JSON, UTF-8) │  JPG bytes   │  TXT bytes   │
│ header length        │                      │ (jpg_size)   │ (txt_size)   │
└──────────────────────┴──────────────────────┴──────────────┴──────────────┘
```

**Header JSON**

```json
{
  "id": 1,
  "jpg_name": "1.jpg",   "jpg_size": 48213, "jpg_sha256": "<hex>",
  "txt_name": "1.txt",   "txt_size": 214,   "txt_sha256": "<hex>"
}
```

**GCS reply** (one line per frame):

| Reply | Meaning |
| :--- | :--- |
| `ACK:<id>:OK` | Both files passed SHA-256 verification and are safely written to disk. |
| `ACK:<id>:ERR_HASH` | Checksum mismatch. The air unit should resend the frame. |

**Safety limits:** header ≤ 64 KB, image ≤ 64 MB, text ≤ 1 MB. File names must match `[A-Za-z0-9_-]{1,64}.(jpg|txt)`. A frame that stalls for more than 30 s is dropped.

---

## 🗂️ Standardized Mission Data Format

Each event is saved in the active mission folder as an image and telemetry pair (`<id>.jpg` + `<id>.txt`), ready for external GIS and reporting tools:

```text
Documents/
└── GCS_MNM_Data/
    ├── session_2026-10-23_16-40-02/
    │   ├── 1.jpg
    │   ├── 1.txt
    │   ├── 2.jpg
    │   └── 2.txt
    └── session_2026-10-24_09-12-55/
        └── ...
```

```text
image_id: 1
timestamp: 2026-10-23 16:45:12.500
latitude: 39.9333635
longitude: 32.8597419
altitude_msl_m: 920.50
altitude_rel_m: 55.20
heading_deg: 142.5
confidence: 0.8950
gps_status: 3D_LOCK
```

---

## 🛠️ Running from Source

**Requirements:** Python **3.10+** and **PyQt5**.

<details open>
<summary><b>🐧 Linux</b></summary>

```bash
git clone https://github.com/narimonjonmurodov/gcs.git
cd gcs
python3 -m pip install PyQt5
python3 GroundControlStation.py
```

</details>

<details open>
<summary><b>🪟 Windows (PowerShell)</b></summary>

```powershell
git clone https://github.com/narimonjonmurodov/gcs.git
cd gcs
py -m pip install PyQt5
py GroundControlStation.py
```

</details>

---

## 🏗️ Building the Installers

<details>
<summary><b>🐧 Linux <code>.deb</code> (Nuitka)</b></summary>

```bash
python3 -m pip install nuitka PyQt5
python3 -m nuitka --standalone --enable-plugin=pyqt5 \
    --output-filename=GroundControlStation.bin GroundControlStation.py
```

Package `GroundControlStation.dist/` as `/opt/GroundControlStation/` together with a `.desktop` entry and icon, then run:

```bash
dpkg-deb --build <package-dir> GroundControlStation_1.0.2_amd64.deb
```

</details>

<details>
<summary><b>🪟 Windows <code>.exe</code> (PyInstaller + Inno Setup)</b></summary>

```powershell
py -m pip install pyinstaller PyQt5
py -m PyInstaller --noconfirm --windowed --name GroundControlStation GroundControlStation.py
```

Then wrap `dist\GroundControlStation\` into `GroundControlStation_1.0.2_Setup.exe` with [Inno Setup](https://jrsoftware.org/isinfo.php).

</details>

---

## 🩺 Troubleshooting

| Symptom | Fix |
| :--- | :--- |
| Badge shows **`PORT 5055 IN USE`** | Another GCS instance or program is using the port. Close it and restart GCS. |
| Air unit cannot connect | Check that the ground PC is set to `192.168.144.20/24`, the firewall allows **TCP 5055**, and `ping 192.168.144.20` works from the Jetson. |
| Linux: window does not open on Wayland | Run with `QT_QPA_PLATFORM=xcb` (the default) or `QT_QPA_PLATFORM=wayland`. |
| **Open in Google Maps** does nothing | The capture has no GPS fix (`N/A`), or no default web browser is set. |
| Where is my data? | `~/Documents/GCS_MNM_Data` on Linux and `%USERPROFILE%\Documents\GCS_MNM_Data` on Windows. |

---

## 📁 Project Structure

```text
gcs/
├── GroundControlStation.py   # Complete application: TCP receiver + PyQt5 user interface
├── assets/
│   ├── logo.png              # Application logo / icon
│   └── screenshot.png        # README screenshot
└── README.md
```

---

## 📝 Changelog

### v1.0.2

- **Fixed:** The receiver could get stuck and stop receiving after a datalink drop (HM30 drop-out, Jetson reboot, or transmitter restart). Each connection now has its own thread, the newest connection replaces a dead one, TCP keep-alive detects broken links, and stalled frames time out after 30 s.
- **Fixed:** A pair re-sent after a lost ACK no longer opens a new session folder. Identical content is simply acknowledged again.
- **Security:** File names received from the network are validated (no path traversal), and header sizes are bounds-checked.
- **Fixed:** No more `QThread destroyed while running` crash on exit. The receiver now shuts down cleanly.
- **Windows:** The listening port is opened with `SO_EXCLUSIVEADDRUSE`, so two programs can no longer share port 5055 silently. A busy port is reported clearly.
- Docs: added the AirUnit integration guide and the new application logo.

### v1.0.0

- First public release of Ground Control Station with Windows and Ubuntu installers.

---

<div align="center">

**Ground Control Station** · Engineered by **Murodov Narimonjon Muxtorovich** · Provided by **MNM**

<sub>If this project helps your UAV operations, consider giving it a ⭐</sub>

</div>
