#!/usr/bin/env python3
"""Make a READ-ONLY Novig key for Slate Ledger. Run this on your own computer, never in CI.

You need the management key you created at novig.com (Profile > Settings > Novig API > Create Key): its key ID and the
.pem file the browser downloaded. This script
  1. makes a brand-new Ed25519 key pair on this computer (slate-ledger-read.pem),
  2. asks Novig to register its PUBLIC half (POST /v3/keys, which always issues a management::read key: it can read,
     it cannot place orders or move money),
  3. prints the new key's ID.
Then put the printed ID in the GitHub secret NOVIG_KEY_ID and the contents of slate-ledger-read.pem in NOVIG_PRIVATE_KEY.
The management key never leaves this computer; you can revoke it in the Novig app afterwards.

    pip install cryptography
    python tools/novig_readonly_key.py --key-id <management key id> --pem ~/Downloads/novig-api-key-<nickname>.pem
"""
import argparse
import base64
import hashlib
import json
import time
import urllib.request

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519

HOST = "https://api.novig.com"


def sign(key, msg):
    if isinstance(key, ed25519.Ed25519PrivateKey):
        return base64.b64encode(key.sign(msg)).decode()
    return base64.b64encode(key.sign(msg, ec.ECDSA(hashes.SHA256()))).decode()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--key-id", required=True, help="the management key's ID (shown in the Novig app)")
    ap.add_argument("--pem", required=True, help="the management key's downloaded .pem file")
    ap.add_argument("--out", default="slate-ledger-read.pem")
    a = ap.parse_args()
    mgmt = serialization.load_pem_private_key(open(a.pem, "rb").read(), password=None)
    new = ed25519.Ed25519PrivateKey.generate()
    pub = new.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    body = json.dumps({"name": "slate-ledger-read", "publicKey": pub, "algorithm": "Ed25519"}).encode()
    ts = str(int(time.time() * 1000))
    canon = "\n".join(["NOVIG-V3", ts, "POST", "/v3/keys", "", hashlib.sha256(body).hexdigest()]).encode()
    req = urllib.request.Request(HOST + "/v3/keys", data=body, method="POST", headers={
        "Content-Type": "application/json", "Accept": "application/json", "Novig-Key-Id": a.key_id,
        "Novig-Timestamp": ts, "Novig-Signature": sign(mgmt, canon)})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            out = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise SystemExit(f"Novig refused it ({e.code}): {e.read()[:300].decode('utf-8', 'replace')}")
    with open(a.out, "wb") as f:
        f.write(new.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    print("Read-only key created.")
    print("  NOVIG_KEY_ID      =", out.get("keyId"))
    print("  NOVIG_PRIVATE_KEY = the full contents of", a.out, "(including the BEGIN / END lines)")


if __name__ == "__main__":
    main()
