#!/usr/bin/env bash
# Slate Ledger: the always-on price loop on a free-tier Google Cloud VM.
#
# Run this in Google Cloud Shell (https://shell.cloud.google.com), signed in as yourself:
#     curl -fsSL https://raw.githubusercontent.com/vincecohen17/slate-ledger/main/tools/gcp/setup.sh -o setup.sh && bash setup.sh
#
# What it makes, in the project you pick (use a project of its own, NOT the Firebase project: Compute Engine needs billing
# on, and turning billing on for the Firebase project would move it off the free Spark plan):
#   - secrets in Secret Manager (you paste each one here; they are never printed, logged or written to the VM's disk)
#   - one e2-micro VM in us-west1 (inside Google's always-free allowance) that runs `engine/run.py` in mode fastloop:
#     every 20 seconds it re-reads the Kalshi / Novig / ProphetX prices on the board and publishes them. READ-ONLY:
#     it sends GET requests to the exchanges and writes prices to your Realtime Database. It places nothing.
# Run it again any time: it keeps what exists and only adds what is missing. Remove everything with: bash setup.sh remove
set -euo pipefail

PROJECT="${PROJECT:-$(gcloud config get-value project 2>/dev/null)}"
ZONE="${ZONE:-us-west1-b}"
VM="${VM:-slate-fast}"
SA="slate-fast"
[ -n "$PROJECT" ] || { echo "Pick a project first:  gcloud config set project <project id>"; exit 1; }
echo "Project: $PROJECT   zone: $ZONE   VM: $VM"

if [ "${1:-}" = "remove" ]; then
  gcloud compute instances delete "$VM" --zone "$ZONE" --project "$PROJECT" --quiet || true
  for s in FIREBASE_SERVICE_ACCOUNT NOVIG_KEY_ID NOVIG_PRIVATE_KEY PROPHETX_ACCESS_KEY PROPHETX_SECRET_KEY; do
    gcloud secrets delete "slate-$s" --project "$PROJECT" --quiet 2>/dev/null || true
  done
  gcloud iam service-accounts delete "$SA@$PROJECT.iam.gserviceaccount.com" --project "$PROJECT" --quiet 2>/dev/null || true
  echo "Removed."; exit 0
fi

gcloud services enable compute.googleapis.com secretmanager.googleapis.com --project "$PROJECT"

# ---- secrets: pasted here, stored in Secret Manager ----
ask() {   # ask <NAME> <what to paste>
  local name="slate-$1"
  if gcloud secrets describe "$name" --project "$PROJECT" >/dev/null 2>&1; then echo "  $1: already stored (to replace it: gcloud secrets delete $name)"; return; fi
  echo; echo "== $1 =="; echo "$2"
  echo "Paste it, press Enter, then Ctrl-D. (Just Ctrl-D to skip: that venue is left out.)"
  local tmp; tmp="$(mktemp)"; trap 'rm -f "$tmp"' RETURN
  cat > "$tmp"
  if [ -s "$tmp" ]; then gcloud secrets create "$name" --project "$PROJECT" --replication-policy automatic --data-file "$tmp" >/dev/null && echo "  stored."; else echo "  skipped."; fi
  rm -f "$tmp"
}
ask FIREBASE_SERVICE_ACCOUNT "The service account JSON for the Slate Ledger Firebase project. Best: a new service account there with only the
'Firebase Realtime Database Admin' role (Firebase console > Project settings > Service accounts > Manage permissions > Create).
The whole JSON file's text."
ask NOVIG_KEY_ID "Novig API key id. Best: a read-only key (tools/novig_readonly_key.py makes one); the loop only reads."
ask NOVIG_PRIVATE_KEY "The private key that goes with that Novig key id (the whole PEM text)."
ask PROPHETX_ACCESS_KEY "ProphetX access key."
ask PROPHETX_SECRET_KEY "ProphetX secret key."

# ---- the VM's own identity: may read those secrets, nothing else ----
gcloud iam service-accounts describe "$SA@$PROJECT.iam.gserviceaccount.com" --project "$PROJECT" >/dev/null 2>&1 ||
  gcloud iam service-accounts create "$SA" --project "$PROJECT" --display-name "Slate Ledger price loop" >/dev/null
gcloud projects add-iam-policy-binding "$PROJECT" --member "serviceAccount:$SA@$PROJECT.iam.gserviceaccount.com" \
  --role roles/secretmanager.secretAccessor --condition None >/dev/null
gcloud projects add-iam-policy-binding "$PROJECT" --member "serviceAccount:$SA@$PROJECT.iam.gserviceaccount.com" \
  --role roles/logging.logWriter --condition None >/dev/null

# ---- what the VM does on every boot ----
STARTUP="$(mktemp)"
cat > "$STARTUP" <<'BOOT'
#!/bin/bash
set -u
export DEBIAN_FRONTEND=noninteractive
command -v git >/dev/null && [ -x /usr/bin/python3 ] && python3 -c "import venv" 2>/dev/null || { apt-get update -qq; apt-get install -y -qq git python3-venv; }
id slate >/dev/null 2>&1 || useradd -r -m -d /opt/slate -s /usr/sbin/nologin slate
fallocate -l 1G /swapfile 2>/dev/null && chmod 600 /swapfile && mkswap -q /swapfile && swapon /swapfile || true     # 1 GB of RAM is tight for pip
cat > /opt/slate/run-fast.sh <<'RUN'
#!/bin/bash
# fetch the code, then the secrets (into this process only), then run the loop
set -u
cd /opt/slate
[ -d app/.git ] || git clone -q --depth 1 https://github.com/vincecohen17/slate-ledger app
git -C app pull -q --ff-only || true
[ -x venv/bin/python ] || python3 -m venv venv
venv/bin/pip install -q --upgrade firebase-admin numpy openpyxl cryptography
mkdir -p data/latest
for s in FIREBASE_SERVICE_ACCOUNT NOVIG_KEY_ID NOVIG_PRIVATE_KEY PROPHETX_ACCESS_KEY PROPHETX_SECRET_KEY; do
  v="$(gcloud secrets versions access latest --secret "slate-$s" 2>/dev/null)" && export "$s=$v"
done
[ -n "${FIREBASE_SERVICE_ACCOUNT:-}" ] || { echo "no FIREBASE_SERVICE_ACCOUNT secret: nothing to publish to"; sleep 300; exit 1; }
export MODE=fastloop DATA_DIR=/opt/slate/data FAST_EVERY_S="${FAST_EVERY_S:-20}" PYTHONUNBUFFERED=1
exec venv/bin/python app/engine/run.py
RUN
chmod 755 /opt/slate/run-fast.sh && chown -R slate:slate /opt/slate
cat > /etc/systemd/system/slate-fast.service <<'UNIT'
[Unit]
Description=Slate Ledger price loop (read-only)
After=network-online.target
Wants=network-online.target
[Service]
User=slate
ExecStart=/opt/slate/run-fast.sh
Restart=always
RestartSec=15
# restart once a day so it picks up engine updates from the repo
RuntimeMaxSec=86400
MemoryMax=700M
[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload && systemctl enable -q slate-fast && systemctl restart slate-fast
BOOT

if gcloud compute instances describe "$VM" --zone "$ZONE" --project "$PROJECT" >/dev/null 2>&1; then
  gcloud compute instances add-metadata "$VM" --zone "$ZONE" --project "$PROJECT" --metadata-from-file startup-script="$STARTUP" >/dev/null
  gcloud compute instances reset "$VM" --zone "$ZONE" --project "$PROJECT" --quiet >/dev/null
  echo "VM existed: startup script updated and the VM restarted."
else
  gcloud compute instances create "$VM" --project "$PROJECT" --zone "$ZONE" --machine-type e2-micro \
    --image-family debian-12 --image-project debian-cloud --boot-disk-size 30GB --boot-disk-type pd-standard \
    --service-account "$SA@$PROJECT.iam.gserviceaccount.com" --scopes cloud-platform \
    --metadata-from-file startup-script="$STARTUP" >/dev/null
  echo "VM created."
fi
rm -f "$STARTUP"

cat <<DONE

Done. The first start takes about 3 minutes (it installs Python packages). Then check it with:

  gcloud compute ssh $VM --zone $ZONE --project $PROJECT --command "sudo journalctl -u slate-fast -n 20 --no-pager"

You should see lines like "fast loop: 84 priced, 3 gone, 4.1 s". On the site's laptop header "exchanges 10s ago" appears.
Stop it:   gcloud compute instances stop $VM --zone $ZONE --project $PROJECT
Remove it: bash setup.sh remove
DONE
