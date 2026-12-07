import os
import json
import re
import hmac
import hashlib
from datetime import datetime, timedelta
import psutil
from flask import Flask, request, render_template, redirect, jsonify, Response, url_for

app = Flask(__name__)
app.secret_key = os.environ.get("SENSELIVE_GATEKEEPER_FLASK_SECRET", "change_me_gatekeeper_session_secret")

SECRET_KEY = os.environ.get(
    "SENSELIVE_LICENSE_SECRET",
    "CHANGE_ME_SENSELIVE_OFFLINE_SECRET_2026"
).encode("utf-8")
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LICENSE_FILE = os.path.join(BASE_DIR, "license.json")
LOGO_FILE = os.path.join(BASE_DIR, "logo.png")
PLATFORM_PORT = int(os.environ.get("PLATFORM_PORT", "8080"))

@app.after_request
def add_cors(response):
    origin = request.headers.get("Origin")
    if origin:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
    else:
        response.headers["Access-Control-Allow-Origin"] = "*"
        
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS, PUT, DELETE"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, X-Requested-With, *"
    response.headers["Access-Control-Allow-Private-Network"] = "true"
    return response

def clean_mac(mac_str):
    return re.sub(r"[^A-Fa-f0-9]", "", mac_str or "").upper()

def get_all_local_macs():
    macs = set()
    try:
        nics = psutil.net_if_addrs()
        for nic_name, addrs in nics.items():
            for addr in addrs:
                if addr.family == psutil.AF_LINK and addr.address:
                    m = clean_mac(addr.address)
                    if len(m) == 12 and m != "000000000000":
                        macs.add(m)
    except Exception:
        pass
    import uuid
    sys_mac = clean_mac(hex(uuid.getnode())[2:].zfill(12))
    if len(sys_mac) == 12 and sys_mac != "000000000000":
        macs.add(sys_mac)
    return list(macs)

def calculate_canonical_signature(payload_dict):
    filtered = {k: v for k, v in payload_dict.items() if k != "signature"}
    canonical_json = json.dumps(filtered, sort_keys=True, separators=(',', ':')).encode('utf-8')
    return hmac.new(SECRET_KEY, canonical_json, hashlib.sha256).hexdigest().upper()

def verify_passkey_string(passkey_str):
    parts = (passkey_str or "").strip().split("-")
    if len(parts) != 4 or parts[0] != "SL":
        return False, "Invalid passkey format. Expected SL-<CLIENT>-<YYYYMMDD>-<SIG>"
    client_code = parts[1]
    expiry_ymd = parts[2]
    sig_provided = parts[3].upper()
    
    expected_sig = hmac.new(SECRET_KEY, f"{client_code}|{expiry_ymd}".encode("utf-8"), hashlib.sha256).hexdigest()[:8].upper()
    if not hmac.compare_digest(sig_provided, expected_sig):
        return False, "Passkey signature verification failed! Invalid key."
        
    try:
        expiry_dt = datetime.strptime(expiry_ymd, "%Y%m%d")
        if datetime.now() > expiry_dt:
            return False, f"Passkey expired on {expiry_dt.strftime('%d-%b-%Y')}."
    except Exception:
        return False, "Invalid date format inside passkey."
        
    return True, {
        "client_name": client_code,
        "platform_mac": "PASSKEY_ACTIVATED",
        "key": passkey_str.strip(),
        "passkey": passkey_str.strip(),
        "active": True,
        "activated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "expires_at": expiry_dt.strftime("%Y-%m-%d 23:59:59")
    }

def verify_license_file(payload):
    if not isinstance(payload, dict) or "signature" not in payload:
        return False, "Invalid license file: missing cryptographic signature."
        
    expected_sig = calculate_canonical_signature(payload)
    if not hmac.compare_digest(payload["signature"], expected_sig):
        return False, "Signature verification failed! File has been altered or tampered with."
        
    lic_mac = clean_mac(payload.get("platform_mac", ""))
    local_macs = [clean_mac(m) for m in get_all_local_macs()]
    if lic_mac != "000000000000" and lic_mac not in local_macs:
        return False, f"Hardware MAC mismatch! Locked to {lic_mac}, but host MACs are {', '.join(local_macs[:2])}."
        
    expires_at_str = payload.get("expires_at")
    if expires_at_str:
        try:
            exp_dt = datetime.strptime(expires_at_str.split(".")[0], "%Y-%m-%d %H:%M:%S")
            if datetime.now() > exp_dt:
                return False, f"License expired on {expires_at_str}. Please renew."
        except Exception:
            pass
            
    passkey = payload.get("passkey", "LIC_FILE")
    return True, {
        "client_name": payload.get("client_name", "SenseLive Client"),
        "platform_mac": lic_mac,
        "key": passkey,
        "passkey": passkey,
        "active": True,
        "total_devices": payload.get("total_devices", len(payload.get("devices", []))),
        "activated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "expires_at": expires_at_str or (datetime.now() + timedelta(days=365)).strftime("%Y-%m-%d %H:%M:%S")
    }

def is_system_licensed():
    if not os.path.exists(LICENSE_FILE):
        return False, "No active license."
    try:
        with open(LICENSE_FILE, "r") as f:
            data = json.load(f)
        expires_at_str = data.get("expires_at")
        if expires_at_str:
            exp_dt = datetime.strptime(expires_at_str.split(".")[0], "%Y-%m-%d %H:%M:%S")
            if datetime.now() > exp_dt:
                return False, f"License expired on {expires_at_str}."
        return True, data
    except Exception as e:
        return False, str(e)

# ----------------- ROUTES ----------------- #

@app.route("/logo.png")
def exact_logo():
    if os.path.exists(LOGO_FILE):
        with open(LOGO_FILE, "rb") as f:
            return Response(f.read(), mimetype="image/png")
    return "", 404

# Heartbeat endpoint queried continuously by Platform frontend on Port 8080
@app.route("/api/status", methods=["GET", "OPTIONS"])
def api_status():
    if request.method == "OPTIONS":
        return Response("", status=204)
        
    licensed, info = is_system_licensed()
    client_name = info.get("client_name", "Client") if isinstance(info, dict) else ""
    
    if licensed and isinstance(info, dict):
        print(f">> [HEARTBEAT SUCCESS] License is ACTIVE for '{client_name}' (Pinging from Port 8080)")
        return jsonify({
            "active": True,
            "status": "ACTIVE",
            "message": "Platform license valid",
            "client_name": client_name,
            "expires_at": info.get("expires_at")
        })
    else:
        print(f">> [HEARTBEAT FAILED] License INACTIVE: {info}")
        return jsonify({
            "active": False,
            "status": "INACTIVE",
            "message": str(info)
        })

@app.route("/activate")
def activate_page():
    return render_template("lock.html")

@app.route("/api/activate", methods=["POST"])
def api_activate():
    # Method A: File Upload (.lic)
    if "license_file" in request.files:
        f = request.files["license_file"]
        if f.filename == "":
            return jsonify({"status": "error", "message": "No file selected."}), 400
        try:
            content = json.loads(f.read().decode("utf-8"))
        except Exception:
            return jsonify({"status": "error", "message": "Invalid file format. Must be a valid JSON .lic file."}), 400
            
        valid, result = verify_license_file(content)
        if not valid:
            return jsonify({"status": "error", "message": result}), 400
            
        with open(LICENSE_FILE, "w") as out:
            json.dump(result, out, indent=2)
            
        print(f">> [ACTIVATION SUCCESS] Unlocked Platform for '{result['client_name']}' until {result['expires_at']}!")
        return jsonify({
            "status": "success",
            "message": f"Platform unlocked for '{result['client_name']}'!",
            "redirect_url": f"http://localhost:{PLATFORM_PORT}"
        })

    # Method B: Passkey Input
    data = request.get_json(silent=True) or {}
    passkey = data.get("passkey", "").strip()
    if passkey:
        valid, result = verify_passkey_string(passkey)
        if not valid:
            return jsonify({"status": "error", "message": result}), 400
            
        with open(LICENSE_FILE, "w") as out:
            json.dump(result, out, indent=2)
            
        print(f">> [ACTIVATION SUCCESS] Unlocked Platform with passkey until {result['expires_at']}!")
        return jsonify({
            "status": "success",
            "message": f"Platform unlocked with 1-Year Passkey!",
            "redirect_url": f"http://localhost:{PLATFORM_PORT}"
        })

    return jsonify({"status": "error", "message": "Please provide either a license file or a passkey."}), 400

@app.route("/", defaults={"path": ""})
@app.route("/<path:path>")
def root_route(path):
    licensed, _ = is_system_licensed()
    if licensed:
        return redirect(f"http://localhost:{PLATFORM_PORT}")
    return redirect(url_for("activate_page"))

if __name__ == "__main__":
    local_macs = get_all_local_macs()
    print("=" * 60)
    print("      SenseLive Physical MAC-Locked Gatekeeper Server")
    print("=" * 60)
    print(f">> Detected Local MAC(s)  : {', '.join(local_macs)}")
    print(">> Listening on Public URL: http://localhost:8085")
    print(f">> Heartbeat Guardian for: http://localhost:{PLATFORM_PORT}")
    print("=" * 60)
    app.run(host="0.0.0.0", port=8085, debug=False)