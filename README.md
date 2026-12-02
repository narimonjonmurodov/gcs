<div align="center">

# Ground Control Station (GCS)

**Real-time aerial imagery, GPS telemetry management, and mission visualization software for unmanned aerial operations.**

<p>
  <img src="./assets/logo.png" alt="Ground Control Station Logo" width="140">
</p>

*Engineered by Murodov Narimonjon Muxtorovich*

![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Ubuntu%20Linux-0f141c?style=for-the-badge)
![Domain](https://img.shields.io/badge/Domain-UAV%20Command%20%26%20Tactical%20GCS-1f6feb?style=for-the-badge)
![Status](https://img.shields.io/badge/Release-Production%20Desktop%20Application-238636?style=for-the-badge)

</div>

---

## Overview & Problem Solved

During unmanned aerial vehicle (UAV) flights, operators frequently face the challenge of receiving high-priority target imagery over wireless datalinks while keeping each captured frame accurately paired with its exact GPS position, altitude, and heading. Manually downloading, matching, and plotting scattered image files and flight logs wastes critical operational time.

**Ground Control Station (GCS)**, provided by **MNM**, solves this challenge by offering a unified, standalone desktop interface for **Windows** and **Ubuntu Linux**. It automatically captures incoming aerial imagery and telemetry in real time, verifies payload integrity, organizes every flight into timestamped mission sessions inside your local `Documents/GCS_MNM_Data` folder, and plots detections directly on an interactive map—eliminating manual post-flight data sorting.

---

## Where It Can Be Used

- **Search & Rescue (SAR) Operations:** Rapidly locate missing persons or vehicles with instant visual confirmation and exact GPS coordinates ready for ground response teams.
- **Aerial Surveillance & Perimeter Security:** Monitor restricted zones, borders, and critical infrastructure with real-time target alerts and persistent session logs.
- **Infrastructure & Industrial Inspection:** Capture, geo-tag, and review aerial images of power lines, pipelines, solar farms, and construction sites.
- **Environmental & Agricultural Monitoring:** Track wildlife, forest fire hotspots, or crop anomalies with organized, repeatable mission archives.
- **UAV Flight Testing & Research:** Evaluate onboard optical payloads, wireless datalink reliability, and detection accuracy during live flight trials.

---

## Key Capabilities

- **Real-Time Image & Telemetry Reception:** Automatically receives aerial images alongside aircraft latitude, longitude, MSL/relative altitude, heading, GPS lock status, and timestamps over a wireless datalink.
- **Interactive Image Inspection:** Smooth zoom, pan, and auto-fit viewing tools to inspect distant targets in full detail.
- **Live Map & Geographical Positioning:** Links every captured image directly to its geographical coordinates with built-in map visualization.
- **End-to-End Data Integrity:** Automatically validates incoming transmissions so corrupted or incomplete files are never logged.
- **Organized Local Storage (`Documents/GCS_MNM_Data`):** Automatically creates dedicated, timestamped mission folders inside your user `Documents/GCS_MNM_Data` directory, keeping all received images and telemetry records safely organized without overwriting past flights.
- **Live Synchronization & Post-Flight Review:** Updates the interface immediately as new detections arrive and allows operators to browse historical mission sessions at any time.
- **Standalone Cross-Platform Deployment:** Available as ready-to-run native installers for both **Windows (`.exe`)** and **Ubuntu Linux (`.deb`)**—no manual environment setup required.

---

## Onboard AirUnit Integration (Edge Vision Pipeline)

This Ground Control Station receives real-time target detections and geotagged telemetry from the companion **[Airborne Edge Vision & Telemetry System](https://github.com/narimonjonmurodov/uav-edge-vision)** running on the aircraft's **NVIDIA Jetson AGX Orin** over the **SIYI HM30 / MK32** wireless datalink (`192.168.144.0/24` subnet).

### Network & Port Configuration for Dual-System Operation

To link the onboard AirUnit with this Ground Control Station:

1. **Ground Station Host (`GCS`):** Configure the ground laptop/PC Ethernet adapter connected to the SIYI MK32 ground unit with static IP **`192.168.144.20`** (subnet mask `255.255.255.0`).
2. **Telemetry & Image Datalink (`TCP 5055`):** Launch this GCS application first (or let it listen on **`0.0.0.0:5055`**). The onboard `air_transmitter.py` daemon connects to **`192.168.144.20:5055`**, transfers each `640×640` target crop (`N.jpg`) and GPS metadata file (`N.txt`), and waits for a SHA-256 verified `ACK:<id>:OK` response before clearing onboard storage.
3. **SIYI ZR10 Camera (`192.168.144.25`):** Remains accessible across the same bridge on **RTSP port `8554`** (`rtsp://192.168.144.25:8554/main.264`) for video and **UDP port `37260`** for gimbal/zoom control.

| Link | Source | Destination | Port | Transport |
| :--- | :--- | :--- | :--- | :--- |
| **Target Crops & GPS Telemetry** | Jetson AGX Orin (`air_transmitter.py`) | Ground Station PC (`192.168.144.20`) | **`5055`** | TCP (SHA-256 Framed) |
| **Live Camera Video** | SIYI ZR10 (`192.168.144.25`) | Jetson Orin / Ground Viewer | **`8554`** | RTSP / H.265 |
| **Gimbal & Optical Zoom Control** | Jetson Orin / Ground Controller | SIYI ZR10 (`192.168.144.25`) | **`37260`** | UDP (SIYI CRC16 SDK) |

---

## Standardized Mission Data Format

Every recorded event is saved inside the active mission directory under `Documents/GCS_MNM_Data/` as a synchronized image and telemetry pair (`<id>.jpg` and `<id>.txt`) for straightforward integration with external GIS and reporting workflows:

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

## How to Use

### 1. Installation
- **Windows:** Download `GroundControlStation_Setup.exe` from [**Releases**](../../releases), run the installer, and launch **GroundControlStation** from your Desktop or Start Menu (firewall rules are configured automatically).
- **Ubuntu Linux (`x86_64`):** Download `GroundControlStation_1.0.0_amd64.deb` from [**Releases**](../../releases) and install it via terminal with `sudo apt install ./GroundControlStation_1.0.0_amd64.deb` *(if `ufw` firewall is enabled, run `sudo ufw allow 5055/tcp` once)*.

### 2. Operation & Workflow
1. **Launch the Station:** Open **GroundControlStation** on the ground computer connected to the same network as your airborne unit. The station automatically listens on **TCP port `5055`** and creates a new timestamped session folder inside `Documents/GCS_MNM_Data/`.
2. **Receive Live Detections:** As the aircraft transmits target detections, each image (`<id>.jpg`) and its matching telemetry record (`<id>.txt`) appear automatically in the dashboard with live GPS coordinates plotted on the map.
3. **Inspect & Review:** Use the image viewer to zoom and pan into detected targets, check altitude/heading/GPS status telemetry, or select any previous mission folder to review historical flights without restarting the application.
