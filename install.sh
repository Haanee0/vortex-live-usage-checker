
#!/usr/bin/env bash

set -Eeuo pipefail

# ==========================================
# VORTEX VPN LIVE USAGE CHECKER
# Ultimate Pro - Linux Installer
# ==========================================

APP_NAME="VORTEX VPN LIVE USAGE CHECKER"
REPO_URL="https://github.com/Haanee0/vortex-live-usage-checker.git"
INSTALL_DIR="/opt/vortex-live-usage-checker"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

log() {
    echo -e "${GREEN}[VORTEX]${NC} $1"
}

warn() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

fail() {
    error "$1"
    exit 1
}

trap 'error "Installation failed at line $LINENO."' ERR

clear || true

echo "=========================================="
echo "       VORTEX VPN INSTALLER"
echo "       LIVE USAGE CHECKER"
echo "=========================================="

# Root check
if [[ "$EUID" -ne 0 ]]; then
    fail "Run this installer as root."
fi

# Operating system check
if [[ ! -f /etc/os-release ]]; then
    fail "Cannot identify Linux distribution."
fi

source /etc/os-release

case "${ID:-}" in
    ubuntu|debian)
        log "Supported operating system: $PRETTY_NAME"
        ;;
    *)
        fail "This installer supports Ubuntu and Debian only."
        ;;
esac

# Architecture check
ARCH="$(uname -m)"

case "$ARCH" in
    x86_64|aarch64|arm64)
        log "Architecture: $ARCH"
        ;;
    *)
        fail "Unsupported architecture: $ARCH"
        ;;
esac

# Domain input
echo
read -r -p "Enter your usage checker domain: " DOMAIN

DOMAIN="${DOMAIN,,}"

if [[ ! "$DOMAIN" =~ ^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$ ]]; then
    fail "Invalid domain name."
fi

echo
read -r -p "Enter email for SSL certificate (optional): " EMAIL

# Check DNS
log "Checking domain DNS..."

if ! getent ahosts "$DOMAIN" >/dev/null 2>&1; then
    fail "Domain DNS is not resolving. Point your domain to this VPS first."
fi

# Install system packages
log "Updating system packages..."

export DEBIAN_FRONTEND=noninteractive

apt-get update

apt-get install -y \
    ca-certificates \
    curl \
    git \
    openssl \
    python3 \
    nginx \
    certbot \
    python3-certbot-nginx

# Install Docker if unavailable
if ! command -v docker >/dev/null 2>&1; then
    log "Installing Docker..."

    apt-get install -y docker.io
fi

systemctl enable --now docker

# Install Docker Compose plugin
if ! docker compose version >/dev/null 2>&1; then
    log "Installing Docker Compose..."

    apt-get install -y docker-compose-v2
fi

docker compose version >/dev/null 2>&1 || \
    fail "Docker Compose is unavailable."

# Clone or update repository
if [[ -d "$INSTALL_DIR/.git" ]]; then
    log "Updating existing VORTEX installation..."

    git -C "$INSTALL_DIR" fetch origin
    git -C "$INSTALL_DIR" pull --ff-only origin main

elif [[ -e "$INSTALL_DIR" ]]; then
    fail "$INSTALL_DIR exists but is not a Git repository."

else
    log "Downloading VORTEX repository..."

    git clone "$REPO_URL" "$INSTALL_DIR"
fi

cd "$INSTALL_DIR"

# Required files
for FILE in \
    app.py \
    requirements.txt \
    Dockerfile \
    docker-compose.yml \
    config.py
do
    [[ -f "$FILE" ]] || fail "Required project file missing: $FILE"
done

# Generate secure application keys
log "Generating encryption keys..."

SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(48))')"

SUBSCRIPTION_KEY="$(
    python3 -c 'import base64,secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())'
)"

PANEL_KEY="$(
    python3 -c 'import base64,secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())'
)"

# Preserve existing .env on reinstall
if [[ -f .env ]]; then
    warn "Existing .env detected. Keeping existing credentials."

else
    cat > .env <<EOF
APP_NAME=VORTEX VPN LIVE USAGE CHECKER
APP_ENV=production
SECRET_KEY=$SECRET_KEY

DATABASE_PATH=/app/database/vortex_usage.db

SUBSCRIPTION_ENCRYPTION_KEY=$SUBSCRIPTION_KEY
PANEL_ENCRYPTION_KEY=$PANEL_KEY

PUBLIC_BASE_URL=https://$DOMAIN

TELEGRAM_CONTACT=@VORTEX_VPN_AD

REFRESH_INTERVAL=3
HISTORY_HOURS=24
REQUEST_TIMEOUT=15

DEBUG=false
EOF

    chmod 600 .env
fi

# Validate required environment variables
for KEY in \
    SECRET_KEY \
    SUBSCRIPTION_ENCRYPTION_KEY \
    PANEL_ENCRYPTION_KEY \
    PUBLIC_BASE_URL
do
    if ! grep -q "^${KEY}=." .env; then
        fail "Missing required environment variable: $KEY"
    fi
done

# Keep Docker application private behind Nginx.
cat > docker-compose.override.yml <<'EOF'
services:
  vortex:
    ports:
      - "127.0.0.1:5000:5000"
EOF

# Create persistent database directory
mkdir -p database
chmod 750 database

# Configure Nginx
log "Configuring Nginx..."

cat > /etc/nginx/sites-available/vortex-live-usage-checker <<EOF
server {
    listen 80;
    listen [::]:80;

    server_name $DOMAIN;

    # Secret usage tokens must not enter access logs.
    access_log off;

    client_max_body_size 1m;

    location / {
        proxy_pass http://127.0.0.1:5000;

        proxy_http_version 1.1;

        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;

        proxy_connect_timeout 15s;
        proxy_send_timeout 30s;
        proxy_read_timeout 30s;
    }
}
EOF

ln -sfn \
    /etc/nginx/sites-available/vortex-live-usage-checker \
    /etc/nginx/sites-enabled/vortex-live-usage-checker

nginx -t

systemctl enable nginx
systemctl reload nginx

# Build and start VORTEX
log "Building VORTEX Docker application..."

docker compose up -d --build

# Wait for backend
log "Waiting for VORTEX backend..."

HEALTHY=false

for ATTEMPT in $(seq 1 30); do
    if curl -fsS \
        http://127.0.0.1:5000/api/health >/dev/null 2>&1
    then
        HEALTHY=true
        break
    fi

    sleep 3
done

if [[ "$HEALTHY" != "true" ]]; then
    docker compose logs --tail=80 vortex || true
    fail "VORTEX backend did not become healthy."
fi

# Configure HTTPS
log "Requesting HTTPS certificate..."

if [[ -n "$EMAIL" ]]; then
    certbot --nginx \
        -d "$DOMAIN" \
        --non-interactive \
        --agree-tos \
        --email "$EMAIL" \
        --redirect || warn "SSL setup failed. Check DNS and firewall."
else
    certbot --nginx \
        -d "$DOMAIN" \
        --non-interactive \
        --agree-tos \
        --register-unsafely-without-email \
        --redirect || warn "SSL setup failed. Check DNS and firewall."
fi

# Final health check
if curl -fsS \
    "http://127.0.0.1:5000/api/health" >/dev/null
then
    log "VORTEX backend is running."
else
    fail "Final backend health check failed."
fi

echo
echo "=========================================="
echo "       VORTEX INSTALLATION FINISHED"
echo "=========================================="

echo
echo "Application: $APP_NAME"
echo "Domain: https://$DOMAIN"
echo "Health: https://$DOMAIN/api/health"
echo "Install directory: $INSTALL_DIR"

echo
warn "Keep $INSTALL_DIR/.env secure."
warn "Back up your encryption keys before upgrades."
warn "Never share customer secret access URLs."

echo
log "VORTEX installation process completed."
