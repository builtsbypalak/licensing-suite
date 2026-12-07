import os
import json
import re
import hmac
import hashlib
from datetime import datetime, timedelta
from database import get_db

SECRET_KEY = os.environ.get(
    "SENSELIVE_LICENSE_SECRET",
    "CHANGE_ME_SENSELIVE_OFFLINE_SECRET_2026"
).encode("utf-8")

# ==============================================================================
# LICENSE DURATION SETTING
# Production: timedelta(days=365)
# ==============================================================================
LICENSE_VALIDITY_DURATION = timedelta(days=365)

def clean_mac(mac_str):
    cleaned = re.sub(r"[^A-Fa-f0-9]", "", mac_str or "").upper()
    return cleaned

def calculate_signature(data_dict):
    """Calculates HMAC-SHA256 over a canonical JSON string (without signature)."""
    filtered = {k: v for k, v in data_dict.items() if k != "signature"}
    canonical_json = json.dumps(filtered, sort_keys=True, separators=(',', ':')).encode('utf-8')
    sig = hmac.new(SECRET_KEY, canonical_json, hashlib.sha256).hexdigest().upper()
    return sig

def generate_passkey_str(client_code, expiry_dt):
    """
    Generates human-readable 1-year passkey string: SL-<CLIENT>-<EXPIRY>-<SIG8>
    """
    client_code_clean = "".join(c for c in (client_code or "").upper() if c.isalnum())[:8] or "CLIENT"
    expiry_ymd = expiry_dt.strftime("%Y%m%d")
    sig = hmac.new(SECRET_KEY, f"{client_code_clean}|{expiry_ymd}".encode("utf-8"), hashlib.sha256).hexdigest()
    sig8 = sig[:8].upper()
    return f"SL-{client_code_clean}-{expiry_ymd}-{sig8}"

def get_client_active_license(client_id):
    """
    Retrieves the currently active license for this client from license_history if it exists.
    Returns license metadata dictionary or None.
    """
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM clients WHERE id = ?", (client_id,))
        client = cursor.fetchone()
        if not client:
            return None
            
        cursor.execute("""
            SELECT * FROM license_history
            WHERE client_id = ?
            ORDER BY id DESC LIMIT 1
        """, (client_id,))
        hist = cursor.fetchone()
        if not hist:
            return None
            
        try:
            payload = json.loads(hist["payload_json"])
            issued_str = payload.get("issued_at") or hist["issued_at"]
            expires_str = payload.get("expires_at")
            
            try:
                issued_dt = datetime.strptime(issued_str, "%Y-%m-%d %H:%M:%S")
            except Exception:
                issued_dt = datetime.now()
                
            if expires_str:
                try:
                    expires_dt = datetime.strptime(expires_str, "%Y-%m-%d %H:%M:%S")
                except Exception:
                    expires_dt = issued_dt + LICENSE_VALIDITY_DURATION
            else:
                expires_dt = issued_dt + LICENSE_VALIDITY_DURATION
                
            now = datetime.now()
            time_left = expires_dt - now
            days_left = max(0, time_left.days)
            is_expired = (now > expires_dt)

            total_seconds = int(time_left.total_seconds())
            if is_expired or total_seconds <= 0:
                time_display = "Expired (Renewal Required)"
            else:
                mins = total_seconds // 60
                secs = total_seconds % 60
                if mins >= 1440:
                    time_display = f"{mins // 1440} Days Remaining"
                elif mins >= 60:
                    time_display = f"{mins // 60} Hours Remaining"
                elif mins > 0:
                    time_display = f"{mins} min {secs}s remaining"
                else:
                    time_display = f"{secs}s remaining"
            
            client_mac_clean = clean_mac(client["mac_address"])
            lic_mac_clean = clean_mac(payload.get("platform_mac", ""))
            mac_matches = (client_mac_clean == lic_mac_clean)
            
            passkey = payload.get("passkey")
            if not passkey:
                passkey = generate_passkey_str(client["code"], expires_dt)
            
            return {
                "payload": payload,
                "file_name": hist["file_name"],
                "history_id": hist["id"],
                "signature": hist["signature"],
                "passkey": passkey,
                "issued_at": issued_dt.strftime("%Y-%m-%d %H:%M:%S"),
                "expires_at": expires_dt.strftime("%Y-%m-%d %H:%M:%S"),
                "days_left": days_left,
                "time_display": time_display,
                "is_expired": is_expired,
                "mac_matches": mac_matches
            }
        except Exception:
            return None

def get_or_create_client_license(client_id, force_renew=False):
    """
    Main license provider:
    - If an active unexpired license exists for this client (and force_renew is False and MAC matches),
      returns that EXACT existing license file and payload (NO duplicate created, SAME passkey).
    - If expired, missing, MAC changed, or force_renew is True:
      generates a brand new 1-year (365 days) license package, logs it once to license_history,
      and returns it.
    """
    if not force_renew:
        active = get_client_active_license(client_id)
        if active and (not active["is_expired"]) and active["mac_matches"]:
            return active["payload"], active["file_name"], False

    # Otherwise, generate a brand new 1-year license
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM clients WHERE id = ?", (client_id,))
        client = cursor.fetchone()
        if not client:
            raise ValueError(f"Client with ID {client_id} not found.")

        cursor.execute("""
            SELECT * FROM devices
            WHERE client_id = ?
            ORDER BY deadline ASC
        """, (client_id,))
        devices = cursor.fetchall()

        mac_raw = clean_mac(client["mac_address"])
        if len(mac_raw) != 12:
            mac_raw = "000000000000"

        now = datetime.now()
        issued_time = now.strftime("%Y-%m-%d %H:%M:%S")
        expiry_dt = now + LICENSE_VALIDITY_DURATION
        expires_time = expiry_dt.strftime("%Y-%m-%d %H:%M:%S")

        passkey = generate_passkey_str(client["code"], expiry_dt)

        device_list = []
        for d in devices:
            device_list.append({
                "device_id": d["device_id"],
                "device_name": d["device_name"],
                "category": d["device_category"] or "Sensor",
                "deadline": d["deadline"]
            })

        payload = {
            "format": "SenseLive-MultiDevice-Lic",
            "version": "2.0",
            "client_name": client["name"],
            "client_code": client["code"],
            "platform_mac": mac_raw,
            "passkey": passkey,
            "issued_at": issued_time,
            "expires_at": expires_time,
            "validity_days": 365,
            "total_devices": len(device_list),
            "devices": device_list
        }

        signature = calculate_signature(payload)
        payload["signature"] = signature

        file_name = f"senselive_{client['code'].lower()}_{mac_raw[:6].lower()}.lic"
        cursor.execute("""
            INSERT INTO license_history (client_id, mac_address, file_name, device_count, payload_json, signature)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (client["id"], client["mac_address"], file_name, len(device_list), json.dumps(payload), signature))
        conn.commit()

        return payload, file_name, True

def get_history_license_payload(history_id):
    """Retrieves the exact historical license package by history ID."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM license_history WHERE id = ?", (history_id,))
        row = cursor.fetchone()
        if not row:
            return None, None
        payload = json.loads(row["payload_json"])
        return payload, row["file_name"]

def verify_license_package(payload):
    """Verifies that the payload signature is untampered."""
    if not isinstance(payload, dict) or "signature" not in payload:
        return False, "Malformed license file."
        
    expected_sig = calculate_signature(payload)
    if not hmac.compare_digest(payload["signature"], expected_sig):
        return False, "Digital signature verification failed! File has been tampered with."
        
    return True, "Valid"
