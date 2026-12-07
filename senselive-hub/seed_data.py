from datetime import datetime, timedelta
from database import init_db, get_db


def seed():
    init_db()
    with get_db() as conn:
        cursor = conn.cursor()

        cursor.execute("SELECT COUNT(*) FROM clients")
        if cursor.fetchone()[0] > 0:
            print("Database already has data. Skipping seed.")
            return

        today = datetime.now().date()

        # 1. Sample Client: Acme Industrial Corp
        cursor.execute("""
            INSERT INTO clients (name, code, mac_address, contact_person, email, phone)
            VALUES ('Acme Industrial Corp', 'ACME', 'AA:BB:CC:DD:EE:FF', 'Alex Mercer', 'admin@example.com', '+1 555-010-1000')
        """)
        client1_id = cursor.lastrowid

        d1_deadline = (today + timedelta(days=300)).strftime("%Y-%m-%d")
        cursor.execute("""
            INSERT INTO devices (client_id, device_id, device_name, device_category, location, deadline)
            VALUES (?, 'EM-INCOMER-01', 'Main Incomer 3-Phase Energy Meter', 'Energy Meter', 'Substation A', ?)
        """, (client1_id, d1_deadline))

        d2_deadline = (today + timedelta(days=14)).strftime("%Y-%m-%d")
        cursor.execute("""
            INSERT INTO devices (client_id, device_id, device_name, device_category, location, deadline)
            VALUES (?, 'VIB-MOTOR-4A', 'Compressor Motor Vibration Sensor', 'Vibration Sensor', 'Compressor House', ?)
        """, (client1_id, d2_deadline))

        d3_deadline = (today - timedelta(days=10)).strftime("%Y-%m-%d")
        cursor.execute("""
            INSERT INTO devices (client_id, device_id, device_name, device_category, location, deadline)
            VALUES (?, 'TEMP-BOILER-02', 'Boiler Exhaust Temperature Sensor', 'Temperature Sensor', 'Boiler Line 2', ?)
        """, (client1_id, d3_deadline))

        # 2. Sample Client: Beta Manufacturing Ltd
        cursor.execute("""
            INSERT INTO clients (name, code, mac_address, contact_person, email, phone)
            VALUES ('Beta Manufacturing Ltd', 'BETA', '11:22:33:44:55:66', 'Jordan Lee', 'ops@example.org', '+1 555-010-2000')
        """)
        client2_id = cursor.lastrowid

        d4_deadline = (today + timedelta(days=180)).strftime("%Y-%m-%d")
        cursor.execute("""
            INSERT INTO devices (client_id, device_id, device_name, device_category, location, deadline)
            VALUES (?, 'PLC-ROBOT-01', 'Assembly Cell PLC Gateway', 'PLC / Gateway', 'Assembly Cell 1', ?)
        """, (client2_id, d4_deadline))

        conn.commit()
        print("Generic sample client & device data seeded successfully!")


if __name__ == "__main__":
    seed()
