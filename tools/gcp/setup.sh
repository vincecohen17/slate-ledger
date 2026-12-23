#!/usr/bin/env bash
# Slate Ledger: the always-on price loop on a free-tier Google Cloud VM.
#
# Run this in Google Cloud Shell (https://shell.cloud.google.com), signed in as yourself:
#     curl -fsSL https://raw.githubusercontent.com/vincecohen17/slate-ledger/main/tools/gcp/setup.sh -o setup.sh && bash setup.sh
#
# Run it in the Slate Ledger Firebase project itself (simplest: the VM signs in to the database as itself, no key file) or in
# any other project (then it asks for a Firebase service account key). Either way the project needs a billing account for
# Compute Engine. Linking one to the Firebase project moves it from the Spark plan to Blaze: the free quotas stay the same,
# but use past them is charged instead of cut off (Firestore reads past 50k a day cost cents, where Spark stops grading
# until midnight). There is no hard spending cap on Blaze, so this script also sets a $5 budget alert.
#
# What it makes:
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

if [ "$(gcloud billing projects describe "$PROJECT" --format='value(billingEnabled)' 2>/dev/null)" != "True" ]; then
  cat <<NOBILL
This project has no billing account yet, and Compute Engine needs one (the VM itself stays in the free allowance).
Link one here, then run this script again:
  https://console.cloud.google.com/billing/linkedaccount?project=$PROJECT
If this is the Firebase project, that link moves it to the Blaze plan (same free quotas; use past them is charged).
NOBILL
  exit 1
fi
gcloud services enable compute.googleapis.com secretmanager.googleapis.com --project "$PROJECT"
# Is this the Firebase project (it has a Realtime Database)? Then the VM signs in as itself and no key file is needed.
SAME=""
if gcloud services list --enabled --project "$PROJECT" --filter="config.name=firebasedatabase.googleapis.com" --format="value(config.name)" 2>/dev/null | grep -q firebasedatabase; then SAME=1; fi
[ -n "$SAME" ] && echo "This is the Firebase project: the VM will use its own identity for the database (no service account key)." \
               || echo "This is not the Firebase project: a Firebase service account key is needed."
# a budget alert (an email at 50% and 100% of \$5 a month): Blaze has no hard cap
BA="$(gcloud billing projects describe "$PROJECT" --format='value(billingAccountName)' 2>/dev/null | sed 's#billingAccounts/##')"
if [ -n "$BA" ] && ! gcloud billing budgets list --billing-account "$BA" --format='value(displayName)' 2>/dev/null | grep -q "slate-ledger 5"; then
  gcloud services enable billingbudgets.googleapis.com --project "$PROJECT" >/dev/null 2>&1 || true
  gcloud billing budgets create --billing-account "$BA" --display-name "slate-ledger 5" --budget-amount 5USD \
    --threshold-rule percent=0.5 --threshold-rule percent=1.0 --filter-projects "projects/$PROJECT" >/dev/null 2>&1 \
    && echo "Budget alert set: emails at \$2.50 and \$5 a month." \
    || echo "Could not set the budget alert here. Set one by hand: https://console.cloud.google.com/billing/budgets"
fi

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
[ -n "$SAME" ] || ask FIREBASE_SERVICE_ACCOUNT "The service account JSON for the Slate Ledger Firebase project. Best: a new service account there with only the
'Firebase Realtime Database Admin' role (Firebase console > Project settings > Service accounts > Manage permissions > Create).
The whole JSON file's text."
ask NOVIG_KEY_ID "Novig API key id. Best: a read-only key (tools/novig_readonly_key.py makes one); the loop only reads."
ask NOVIG_PRIVATE_KEY "The private key that goes with that Novig key id (the whole PEM text)."
ask PROPHETX_ACCESS_KEY "ProphetX access key."
ask PROPHETX_SECRET_KEY "ProphetX secret key."

# ---- the VM's own identity: may read those secrets, nothing else ----
gcloud iam service-accounts describe "$SA@$PROJECT.iam.gserviceaccount.com" --project "$PROJECT" >/dev/null 2>&1 ||
  gcloud iam service-accounts create "$SA" --project "$PROJECT" --display-name "Slate Ledger price loop" >/dev/null
# A service account just created can take up to a minute to exist everywhere: the first grant then fails with "does not
# exist" (Dec 17, Vince's first run). Each grant is retried until it takes.
bind() {   # bind <role>
  local i
  for i in 1 2 3 4 5 6 7 8; do
    gcloud projects add-iam-policy-binding "$PROJECT" --member "serviceAccount:$SA@$PROJECT.iam.gserviceaccount.com" \
      --role "$1" --condition None >/dev/null 2>&1 && return 0
    echo "  waiting for the new service account to be ready ($i)..."; sleep 10
  done
  echo "Could not grant $1 to $SA. Wait a minute and run this script again."; return 1
}
bind roles/secretmanager.secretAccessor
bind roles/logging.logWriter
[ -z "$SAME" ] || bind roles/firebasedatabase.admin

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
# fetch + reset, never pull: the loop's own update check fetches with --depth 1, which leaves nothing to fast-forward along
git -C app fetch -q --depth 1 origin main && git -C app reset -q --hard FETCH_HEAD || true
[ -x venv/bin/python ] || python3 -m venv venv
venv/bin/pip install -q --upgrade firebase-admin numpy openpyxl cryptography
mkdir -p data/latest
for s in FIREBASE_SERVICE_ACCOUNT NOVIG_KEY_ID NOVIG_PRIVATE_KEY PROPHETX_ACCESS_KEY PROPHETX_SECRET_KEY; do
  v="$(gcloud secrets versions access latest --secret "slate-$s" 2>/dev/null)" && export "$s=$v"
done
# no FIREBASE_SERVICE_ACCOUNT secret = a VM inside the Firebase project: the engine signs in as the VM itself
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
    --service-account "$SA@$PROJECT.iam.gserviceaccount.com" \
    --scopes cloud-platform,userinfo-email,https://www.googleapis.com/auth/firebase.database \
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
