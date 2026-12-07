# SenseLive Offline Licensing & Gatekeeper Suite

An offline, hardware node-locked licensing and security enforcement suite for on-premise **SenseLive Platform** deployments in air-gapped industrial environments.

## Architecture Overview

| Component | Default Port | Role |
| :--- | :--- | :--- |
| **SenseLive License Hub** (`senselive-hub/`) | `5000` | Admin portal to register clients & MAC addresses, track IoT device deadlines, generate/renew signed `.lic` packages, and review audit history. |
| **SenseLive Gatekeeper** (`gatekeeper/`) | `8085` | On-premise enforcement daemon that verifies HMAC-SHA256 signatures, binds activation to the host's physical MAC address, serves `/api/status`, and hosts `/activate`. |
| **Guarded SenseLive Platform** | `8080` | Platform UI patched with a 15-second heartbeat script (`patch_redirect.py`) that auto-redirects to `:8085/activate` when unlicensed or expired. |
| **Industrial MQTT Broker** | `1883` | Runs 24/7 uninterrupted for sensor/PLC telemetry regardless of UI license state. |

## Repository Layout

```text
senselive-licensing-suite/
├── .env.example
├── .gitignore
├── requirements.txt
├── README.md
├── docs/
│   └── SenseLive_Licensing_Gatekeeper_Documentation.docx
├── senselive-hub/
│   ├── app.py
│   ├── database.py
│   ├── license_engine.py
│   ├── seed_data.py
│   ├── start_hub.bat
│   ├── static/
│   └── templates/
└── gatekeeper/
    ├── gatekeeper.py
    ├── keygen.py
    ├── patch_redirect.py
    ├── logo.png
    └── templates/
        └── lock.html
```

## Quick Start

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure Environment Secret

Copy `.env.example` to `.env` (or export environment variables) and set a strong shared secret on both the License Hub and Gatekeeper:

```powershell
$env:SENSELIVE_LICENSE_SECRET="your-private-production-secret"
```

### 3. Start SenseLive License Hub (Admin Portal — Port `5000`)

```bash
cd senselive-hub
python seed_data.py   # Optional: populates generic sample client/device records
python app.py
```

Open `http://localhost:5000` in your browser to add clients, enter each client server's physical MAC address (`getmac`), and export or renew 1-year `.lic` packages.

### 4. Start SenseLive Gatekeeper (Client Server — Port `8085`)

> **Security Note:** Never deploy `senselive-hub/` or `gatekeeper/keygen.py` to client production machines. Ship only `gatekeeper.py`, `templates/lock.html`, and `logo.png`.

```bash
cd gatekeeper
python gatekeeper.py
```

Open `http://localhost:8085/activate` to upload a `.lic` file or enter a 1-year passkey (`SL-<CLIENT>-<YYYYMMDD>-<SIG8>`).

### 5. Patch the Platform UI Archive (One-Time Deployment Step)

Back up your Platform JAR before patching, then inject the 15-second license heartbeat:

```bash
python gatekeeper/patch_redirect.py "C:\path\to\platform.jar"
```

## Documentation

Full architecture diagrams, cryptographic schema details, and SOP runbooks are available in [docs/SenseLive_Licensing_Gatekeeper_Documentation.docx](docs/SenseLive_Licensing_Gatekeeper_Documentation.docx).

## Author

Palak Rahangdale
