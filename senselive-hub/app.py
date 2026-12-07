import os
import json
from datetime import datetime, timedelta
from flask import Flask, render_template, request, redirect, url_for, flash, Response
from database import get_db, init_db
from license_engine import (
    get_or_create_client_license,
    get_client_active_license,
    get_history_license_payload,
    clean_mac
)

app = Flask(__name__)
app.secret_key = os.environ.get("SENSELIVE_HUB_FLASK_SECRET", "change_me_hub_session_secret")
app.config['TEMPLATES_AUTO_RELOAD'] = True

# Helper to classify device deadlines
def get_deadline_status(deadline_str):
    try:
        deadline = datetime.strptime(deadline_str, "%Y-%m-%d").date()
        today = datetime.now().date()
        days_left = (deadline - today).days
        
        if days_left < 0:
            return "Expired", "danger", days_left
        elif days_left <= 30:
            return "Expiring Soon", "warning", days_left
        else:
            return "Active", "success", days_left
    except Exception:
        return "Unknown", "secondary", 0

@app.context_processor
def utility_processor():
    return dict(get_deadline_status=get_deadline_status)

# ----------------- ROUTES ----------------- #

@app.route("/")
def dashboard():
    with get_db() as conn:
        cursor = conn.cursor()
        
        # Clients count & license checks
        cursor.execute("""
            SELECT c.*, 
                   COUNT(DISTINCT d.id) as device_count
            FROM clients c
            LEFT JOIN devices d ON c.id = d.client_id
            GROUP BY c.id
            ORDER BY c.name ASC
        """)
        clients_raw = cursor.fetchall()
        total_clients = len(clients_raw)

        clients_summary = []
        active_licenses = 0
        expired_licenses = 0

        for c in clients_raw:
            lic = get_client_active_license(c["id"])
            if lic:
                if lic["is_expired"]:
                    expired_licenses += 1
                    status_text = "Expired"
                    badge_class = "badge-danger"
                elif not lic["mac_matches"]:
                    status_text = "MAC Mismatch"
                    badge_class = "badge-warning"
                else:
                    active_licenses += 1
                    status_text = "Active"
                    badge_class = "badge-success"
                time_disp = lic["time_display"]
            else:
                status_text = "Not Issued"
                badge_class = "badge-secondary"
                time_disp = "None"

            c_dict = dict(c)
            c_dict["license_status"] = status_text
            c_dict["license_badge"] = badge_class
            c_dict["license_time"] = time_disp
            c_dict["license_info"] = lic
            clients_summary.append(c_dict)
        
        # Devices stats (Directly from clients, no servers join)
        cursor.execute("""
            SELECT d.*, c.name as client_name, c.code as client_code, c.mac_address
            FROM devices d
            JOIN clients c ON d.client_id = c.id
            ORDER BY d.deadline ASC
        """)
        devices = cursor.fetchall()
        
        total_devices = len(devices)
        active_count = 0
        expiring_soon_count = 0
        expired_count = 0
        
        device_rows = []
        for d in devices:
            status_text, status_badge, days_left = get_deadline_status(d["deadline"])
            if status_text == "Active":
                active_count += 1
            elif status_text == "Expiring Soon":
                expiring_soon_count += 1
            elif status_text == "Expired":
                expired_count += 1
                
            device_rows.append({
                "id": d["id"],
                "client_id": d["client_id"],
                "client_name": d["client_name"],
                "client_code": d["client_code"],
                "mac_address": d["mac_address"],
                "device_id": d["device_id"],
                "device_name": d["device_name"],
                "category": d["device_category"],
                "deadline": d["deadline"],
                "status_text": status_text,
                "status_badge": status_badge,
                "days_left": days_left
            })
            
    return render_template(
        "dashboard.html",
        total_clients=total_clients,
        active_licenses=active_licenses,
        expired_licenses=expired_licenses,
        total_devices=total_devices,
        active_count=active_count,
        expiring_soon_count=expiring_soon_count,
        expired_count=expired_count,
        devices=device_rows,
        clients=clients_summary
    )

@app.route("/clients")
def clients_view():
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT c.*, 
                   COUNT(DISTINCT d.id) as device_count
            FROM clients c
            LEFT JOIN devices d ON c.id = d.client_id
            GROUP BY c.id
            ORDER BY c.created_at DESC
        """)
        clients_raw = cursor.fetchall()
        clients = []
        for c in clients_raw:
            lic = get_client_active_license(c["id"])
            if lic:
                if lic["is_expired"]:
                    status_text = "Expired"
                    badge_class = "badge-danger"
                elif not lic["mac_matches"]:
                    status_text = "MAC Mismatch"
                    badge_class = "badge-warning"
                else:
                    status_text = "Active"
                    badge_class = "badge-success"
                time_disp = lic["time_display"]
            else:
                status_text = "Not Issued"
                badge_class = "badge-secondary"
                time_disp = "None"

            c_dict = dict(c)
            c_dict["license_status"] = status_text
            c_dict["license_badge"] = badge_class
            c_dict["license_time"] = time_disp
            c_dict["license_info"] = lic
            clients.append(c_dict)

    return render_template("clients.html", clients=clients)

@app.route("/client/<int:client_id>")
def client_detail(client_id):
    with get_db() as conn:
        cursor = conn.cursor()
        
        # Client
        cursor.execute("SELECT * FROM clients WHERE id = ?", (client_id,))
        client = cursor.fetchone()
        if not client:
            flash("Client not found.", "danger")
            return redirect(url_for("clients_view"))
            
        # Devices for this client
        cursor.execute("""
            SELECT d.*
            FROM devices d
            WHERE d.client_id = ?
            ORDER BY d.deadline ASC
        """, (client_id,))
        devices_raw = cursor.fetchall()
        
        devices = []
        for d in devices_raw:
            st, bg, days = get_deadline_status(d["deadline"])
            devices.append({
                "id": d["id"],
                "device_id": d["device_id"],
                "device_name": d["device_name"],
                "category": d["device_category"],
                "location": d["location"],
                "deadline": d["deadline"],
                "status_text": st,
                "status_badge": bg,
                "days_left": days
            })
            
        license_info = get_client_active_license(client_id)
            
    return render_template("client_detail.html", client=client, devices=devices, license_info=license_info)

# ----------------- ACTION ENDPOINTS ----------------- #

@app.route("/api/clients/add", methods=["POST"])
def add_client():
    name = request.form.get("name", "").strip()
    code = request.form.get("code", "").strip().upper()
    mac_raw = clean_mac(request.form.get("mac_address", "").strip())
    contact_person = request.form.get("contact_person", "").strip()
    email = request.form.get("email", "").strip()
    phone = request.form.get("phone", "").strip()
    
    if not name or not code:
        flash("Client Name and Client Code are required.", "danger")
        return redirect(request.referrer or url_for("clients_view"))
        
    formatted_mac = "00-00-00-00-00-00"
    if mac_raw and len(mac_raw) == 12:
        formatted_mac = ":".join(mac_raw[i:i+2] for i in range(0, 12, 2))
        
    try:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO clients (name, code, mac_address, contact_person, email, phone)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (name, code, formatted_mac, contact_person, email, phone))
            conn.commit()
            client_id = cursor.lastrowid
        flash(f"Client '{name}' created successfully!", "success")
        return redirect(url_for("client_detail", client_id=client_id))
    except Exception as e:
        flash(f"Error adding client: {e}", "danger")
        return redirect(request.referrer or url_for("clients_view"))

@app.route("/api/clients/<int:client_id>/update_mac", methods=["POST"])
def update_client_mac(client_id):
    raw_mac = clean_mac(request.form.get("mac_address", "").strip())
    if len(raw_mac) != 12:
        flash("Invalid MAC address. Must be 12 hex characters.", "danger")
        return redirect(url_for("client_detail", client_id=client_id))
        
    formatted_mac = ":".join(raw_mac[i:i+2] for i in range(0, 12, 2))
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE clients SET mac_address = ? WHERE id = ?", (formatted_mac, client_id))
        conn.commit()
        
    flash(f"Platform MAC Address updated to {formatted_mac}!", "success")
    return redirect(url_for("client_detail", client_id=client_id))

@app.route("/api/devices/add", methods=["POST"])
def add_device():
    client_id = request.form.get("client_id")
    device_id = request.form.get("device_id", "").strip()
    device_name = request.form.get("device_name", "").strip()
    category = request.form.get("category", "Sensor").strip()
    location = request.form.get("location", "").strip()
    deadline = request.form.get("deadline", "").strip()
    
    if not deadline:
        deadline = (datetime.now() + timedelta(days=366)).strftime("%Y-%m-%d")
        
    if not device_id or not device_name:
        flash("Device ID and Device Name are required.", "danger")
        return redirect(url_for("client_detail", client_id=client_id))
        
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO devices (client_id, device_id, device_name, device_category, location, deadline)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (client_id, device_id, device_name, category, location, deadline))
        conn.commit()
        
    flash(f"IoT Device '{device_name}' added with deadline {deadline}!", "success")
    return redirect(url_for("client_detail", client_id=client_id))

@app.route("/api/devices/<int:device_id>/renew", methods=["POST"])
def renew_device(device_id):
    years = int(request.form.get("years", 1))
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT deadline, client_id, device_name FROM devices WHERE id = ?", (device_id,))
        row = cursor.fetchone()
        if not row:
            flash("Device not found.", "danger")
            return redirect(request.referrer or url_for("dashboard"))
            
        cur_deadline_str = row["deadline"]
        client_id = row["client_id"]
        dev_name = row["device_name"]
        
        try:
            cur_date = datetime.strptime(cur_deadline_str, "%Y-%m-%d").date()
        except Exception:
            cur_date = datetime.now().date()
            
        base_date = max(cur_date, datetime.now().date())
        new_deadline = (base_date + timedelta(days=365 * years + 1)).strftime("%Y-%m-%d")
        
        cursor.execute("""
            UPDATE devices 
            SET deadline = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (new_deadline, device_id))
        conn.commit()
        
    flash(f"Successfully renewed '{dev_name}' for {years} year(s)! New Deadline: {new_deadline}", "success")
    return redirect(request.referrer or url_for("client_detail", client_id=client_id))

@app.route("/api/devices/<int:device_id>/delete", methods=["POST"])
def delete_device(device_id):
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT client_id, device_name FROM devices WHERE id = ?", (device_id,))
        row = cursor.fetchone()
        if row:
            client_id = row["client_id"]
            name = row["device_name"]
            cursor.execute("DELETE FROM devices WHERE id = ?", (device_id,))
            conn.commit()
            flash(f"Device '{name}' removed.", "info")
            return redirect(request.referrer or url_for("client_detail", client_id=client_id))
    return redirect(url_for("dashboard"))

@app.route("/api/license/export/<int:client_id>")
def export_license(client_id):
    try:
        # Re-downloads existing 1-year key if active; generates new only if missing or expired (> 365 days)
        payload, file_name, was_new = get_or_create_client_license(client_id, force_renew=False)
        json_bytes = json.dumps(payload, indent=2).encode('utf-8')
        
        return Response(
            json_bytes,
            mimetype="application/octet-stream",
            headers={"Content-Disposition": f"attachment;filename={file_name}"}
        )
    except Exception as e:
        flash(f"Error accessing license file: {e}", "danger")
        return redirect(request.referrer or url_for("dashboard"))

@app.route("/api/license/renew/<int:client_id>", methods=["POST"])
def renew_client_license(client_id):
    try:
        payload, file_name, _ = get_or_create_client_license(client_id, force_renew=True)
        flash(f"New 1-year license passkey successfully generated! Valid until {payload.get('expires_at')}.", "success")
    except Exception as e:
        flash(f"Error renewing license: {e}", "danger")
    return redirect(url_for("client_detail", client_id=client_id))

@app.route("/api/license/download/<int:history_id>")
def download_history_license(history_id):
    try:
        payload, file_name = get_history_license_payload(history_id)
        if not payload:
            flash("License history record not found.", "danger")
            return redirect(url_for("history_view"))
            
        json_bytes = json.dumps(payload, indent=2).encode('utf-8')
        return Response(
            json_bytes,
            mimetype="application/octet-stream",
            headers={"Content-Disposition": f"attachment;filename={file_name}"}
        )
    except Exception as e:
        flash(f"Error downloading license history: {e}", "danger")
        return redirect(url_for("history_view"))

@app.route("/history")
def history_view():
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT lh.*, c.name as client_name, c.code as client_code
            FROM license_history lh
            JOIN clients c ON lh.client_id = c.id
            ORDER BY lh.issued_at DESC
        """)
        history_raw = cursor.fetchall()
        
        history = []
        for h in history_raw:
            passkey = None
            expires_at = None
            try:
                p = json.loads(h["payload_json"])
                passkey = p.get("passkey")
                expires_at = p.get("expires_at")
            except Exception:
                pass
            history.append({
                "id": h["id"],
                "client_id": h["client_id"],
                "client_name": h["client_name"],
                "client_code": h["client_code"],
                "mac_address": h["mac_address"],
                "file_name": h["file_name"],
                "device_count": h["device_count"],
                "signature": h["signature"],
                "issued_at": h["issued_at"],
                "passkey": passkey,
                "expires_at": expires_at
            })
    return render_template("history.html", history=history)

if __name__ == "__main__":
    init_db()
    print("==================================================================")
    print("    SenseLive License & Device Management Hub Running")
    print("==================================================================")
    print(">> Open URL : http://localhost:5000")
    print("==================================================================")
    app.run(host="0.0.0.0", port=5000, debug=True)
