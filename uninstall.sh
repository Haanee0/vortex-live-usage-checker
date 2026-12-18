
#!/usr/bin/env bash

set -Eeuo pipefail

APP_NAME="VORTEX VPN LIVE USAGE CHECKER"
APP_DIR="/opt/vortex-live-usage-checker"
NGINX_SITE="vortex-live-usage-checker"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

info() {
    echo -e "${GREEN}[VORTEX]${NC} $1"
}

warn() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

if [[ "${EUID}" -ne 0 ]]; then
    error "Run this script as root."
    exit 1
fi

echo
echo "========================================"
echo "  VORTEX VPN - UNINSTALLER"
echo "========================================"
echo

if [[ ! -d "$APP_DIR" ]]; then
    warn "VORTEX installation directory was not found."
    exit 0
fi

echo "This will remove:"
echo "- VORTEX Docker containers"
echo "- VORTEX Docker configuration"
echo "- VORTEX Nginx configuration"
echo "- VORTEX application directory"
echo
warn "Database and .env will be preserved by default."
echo

read -r -p "Continue uninstall? (yes/no): " CONFIRM

if [[ "$CONFIRM" != "yes" ]]; then
    info "Uninstall cancelled."
    exit 0
fi

cd "$APP_DIR"

if command -v docker >/dev/null 2>&1; then
    if docker compose version >/dev/null 2>&1; then
        info "Stopping VORTEX Docker services..."

        docker compose down || warn "Docker services could not be stopped."
    fi
fi

info "Removing VORTEX Nginx configuration..."

rm -f "/etc/nginx/sites-enabled/$NGINX_SITE"
rm -f "/etc/nginx/sites-available/$NGINX_SITE"

if command -v nginx >/dev/null 2>&1; then
    if nginx -t >/dev/null 2>&1; then
        systemctl reload nginx || true
    else
        warn "Nginx configuration test failed. Reload skipped."
    fi
fi

echo
warn "Application data and secrets are still important."
echo "The following directory will be preserved:"
echo "$APP_DIR"
echo

read -r -p "Delete the entire VORTEX directory including database and .env? (yes/no): " DELETE_DATA

if [[ "$DELETE_DATA" == "yes" ]]; then
    info "Deleting VORTEX application data..."
    rm -rf -- "$APP_DIR"
else
    info "Application files and data preserved."
fi

echo
info "VORTEX uninstall process completed."
echo
echo "Docker and Nginx were NOT uninstalled."
echo "Other applications and Docker volumes were NOT intentionally removed."
echo
