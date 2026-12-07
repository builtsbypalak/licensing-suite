import os
import re
import hmac
import hashlib
from datetime import datetime, timedelta

# Shared signing secret (set SENSELIVE_LICENSE_SECRET in production)
SECRET_KEY = os.environ.get(
    "SENSELIVE_LICENSE_SECRET",
    "CHANGE_ME_SENSELIVE_OFFLINE_SECRET_2026"
).encode("utf-8")


def clean_mac_address(mac_input):
    """Strips colons, hyphens, and spaces to get clean 12-character MAC hex."""
    cleaned = re.sub(r"[^A-Fa-f0-9]", "", mac_input).upper()
    if len(cleaned) != 12:
        raise ValueError(f"Invalid MAC address '{mac_input}'. Must be 12 hex characters (e.g. AA-BB-CC-DD-EE-FF).")
    return cleaned


def generate_signature(client_code, mac_address, expiry_str):
    """Creates a cryptographic HMAC-SHA256 signature binding client, MAC, and expiry."""
    message = f"{client_code}|{mac_address}|{expiry_str}".encode("utf-8")
    sig = hmac.new(SECRET_KEY, message, hashlib.sha256).hexdigest()
    return sig[:8].upper()


def generate_passkey(client_name, mac_address, days=366):
    """Generates a 1-year passkey locked strictly to 1 physical MAC address."""
    client_code = "".join(c for c in client_name.upper() if c.isalnum())[:8] or "CLIENT"
    clean_mac = clean_mac_address(mac_address)

    expiry_date = datetime.now() + timedelta(days=days)
    expiry_str = expiry_date.strftime("%Y%m%d")

    signature = generate_signature(client_code, clean_mac, expiry_str)

    passkey = f"SL-{client_code}-{clean_mac}-{expiry_str}-{signature}"
    formatted_mac = ":".join(clean_mac[i:i+2] for i in range(0, 12, 2))

    return passkey, formatted_mac, expiry_date.strftime("%d-%b-%Y")


if __name__ == "__main__":
    print("\n" + "=" * 65)
    print("      SenseLive Physical MAC-Locked Passkey Generator")
    print("=" * 65)

    client = input("Enter Client Name (e.g. ACME)            : ").strip() or "DEMO"
    raw_mac = input("Enter Client Server MAC (e.g. AA-BB-CC-DD-EE-FF): ").strip()

    try:
        key, mac_fmt, expiry = generate_passkey(client, raw_mac, days=366)
        print("\n" + "-" * 65)
        print(f"Client Name     : {client}")
        print(f"Locked to MAC   : {mac_fmt}")
        print("Validity Period : 1 Year (366 Days)")
        print(f"Expiry Date     : {expiry}")
        print(f"Passkey         : {key}")
        print("-" * 65)
        print("Passkey generated successfully! Email this passkey to the client.\n")
    except ValueError as e:
        print(f"\n[ERROR] {e}\n")
