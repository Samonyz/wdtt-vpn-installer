#!/bin/bash
# ==============================================================================
#  WDTT VPN — run this directly ON THE VPS as root (not from your local machine).
#  For the Secure Shell / terminal workflow, where you're already inside an
#  SSH session on the box. For remote (client-side) install, use install.sh
#  from this repo instead.
#
#    curl -fsSL https://raw.githubusercontent.com/Samonyz/wdtt-vpn-installer/main/vps-install.sh | bash
#
#  Nothing is cached in this repo: downloads the current official WDTT
#  release from GitHub and extracts assets/server + assets/deploy.sh
#  (APK is just a zip file).
# ==============================================================================
set -euo pipefail

REPO="amurcanov/proxy-turn-vk-android"
DTLS_PORT="${WDTT_DTLS_PORT:-56000}"
WG_PORT="${WDTT_WG_PORT:-56001}"

if [ "$(id -u)" -ne 0 ]; then
    echo "✗ Run as root." >&2
    exit 1
fi

echo "[1/4] Checking ports ${DTLS_PORT}/udp and ${WG_PORT}/udp..."
BUSY="$(ss -tulnp | grep -E ":(${DTLS_PORT}|${WG_PORT}) " || true)"
if [ -n "$BUSY" ]; then
    echo "  Already in use:"
    echo "$BUSY" | sed 's/^/  /'
    read -rp "  Continue anyway? [y/N] " ans
    [ "${ans,,}" = "y" ] || { echo "Aborted."; exit 1; }
else
    echo "  Free."
fi

echo "[2/4] Generating server password..."
WDTT_PASSWORD="$(openssl rand -hex 12)"

echo "[3/4] Downloading latest WDTT release and extracting..."
command -v curl  >/dev/null 2>&1 || (apt-get update -y && apt-get install -y curl)  || (dnf install -y curl)  || (yum install -y curl)
command -v unzip >/dev/null 2>&1 || (apt-get update -y && apt-get install -y unzip) || (dnf install -y unzip) || (yum install -y unzip)

APK_URL="$(curl -s https://api.github.com/repos/$REPO/releases/latest \
    | grep -o '"browser_download_url": *"[^"]*universal\.apk"' \
    | sed -E 's/.*"(https[^"]+)"/\1/')"

if [ -z "$APK_URL" ]; then
    echo "✗ Could not find an APK URL in the latest $REPO release" >&2
    exit 1
fi

rm -rf /tmp/wdtt-fetch && mkdir -p /tmp/wdtt-fetch
curl -sL -o /tmp/wdtt-fetch/wdtt.apk "$APK_URL"
unzip -o -q /tmp/wdtt-fetch/wdtt.apk assets/server assets/deploy.sh -d /tmp/wdtt-fetch
mv /tmp/wdtt-fetch/assets/server    /tmp/wdtt-server
mv /tmp/wdtt-fetch/assets/deploy.sh /tmp/deploy.sh
chmod +x /tmp/wdtt-server /tmp/deploy.sh
rm -rf /tmp/wdtt-fetch

echo "[4/4] Installing (systemd service wdtt.service)..."
WDTT_DTLS_PORT="$DTLS_PORT" WDTT_WG_PORT="$WG_PORT" WDTT_ARGS="-password $WDTT_PASSWORD" bash /tmp/deploy.sh install

echo "Checking service..."
systemctl is-active wdtt && ss -tulnp | grep -E ":(${DTLS_PORT}|${WG_PORT}) "

SERVER_IP="$(curl -s --max-time 3 https://api.ipify.org || echo '<this server IP>')"

cat <<EOF

════════════════════════════════════════════════════════════
✅ Done. WDTT app Tunnel tab:

   Server IP:  $SERVER_IP
   Password:   $WDTT_PASSWORD

Password isn't saved anywhere else — copy it now.
════════════════════════════════════════════════════════════
EOF
