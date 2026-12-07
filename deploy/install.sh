#!/usr/bin/env bash
# =====================================================================
# Cai dat bot VN30F1M Supertrend len VPS Ubuntu/Debian - chay 24/7
#
#   sudo bash deploy/install.sh
#
# Script se:
#   1. Cai Docker + compose plugin
#   2. Tao file .env tu .env.example (neu chua co)
#   3. Build & start toan bo stack
#   4. Dang ky webhook Telegram
#   5. Cai cron tu renew SSL
# =====================================================================
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$APP_DIR"

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; NC='\033[0m'
log()  { echo -e "${GREEN}[install]${NC} $*"; }
warn() { echo -e "${YELLOW}[warn]${NC} $*"; }
err()  { echo -e "${RED}[error]${NC} $*"; }

# ---------------------------------------------------------------------
# 1. Docker
# ---------------------------------------------------------------------
install_docker() {
    if command -v docker >/dev/null 2>&1; then
        log "Docker da co: $(docker --version)"
    else
        log "Cai Docker..."
        curl -fsSL https://get.docker.com | sh
        systemctl enable --now docker
    fi
    if ! docker compose version >/dev/null 2>&1; then
        log "Cai docker compose plugin..."
        apt-get update -y
        apt-get install -y docker-compose-plugin || {
            warn "Khong cai duoc compose plugin, thu pip..."
            pip3 install docker-compose
        }
    fi
}

# ---------------------------------------------------------------------
# 2. .env
# ---------------------------------------------------------------------
setup_env() {
    if [ -f .env ]; then
        log ".env da ton tai - giu nguyen"
    else
        [ -f .env.example ] || { err "Thieu .env.example"; exit 1; }
        cp .env.example .env
        log "Da tao .env tu .env.example - hay sua gia tri truoc khi start"
        warn "Can sua: DOMAIN, POSTGRES_PASSWORD, GOOGLE_CLIENT_ID/SECRET, TELEGRAM_BOT_TOKEN"
        read -rp "Nhan Enter sau khi da sua .env..." _
    fi
    # Tao secret key ngau nhien neu chua co
    if ! grep -q '^SECRET_KEY=..' .env; then
        KEY="$(head -c 32 /dev/urandom | base64)"
        sed -i "s|^SECRET_KEY=.*|SECRET_KEY=${KEY}|" .env
        log "Da sinh SECRET_KEY ngau nhien"
    fi
}

# ---------------------------------------------------------------------
# 3. Build & start
# ---------------------------------------------------------------------
start_stack() {
    log "Build image..."
    docker compose build
    log "Khoi dong stack..."
    docker compose up -d
    log "Dang cho cac container healthy..."
    sleep 10
    docker compose ps
}

# ---------------------------------------------------------------------
# 4. Webhook Telegram
# ---------------------------------------------------------------------
setup_telegram() {
    if ! grep -q '^TELEGRAM_BOT_TOKEN=..' .env; then
        warn "Chua co TELEGRAM_BOT_TOKEN - bo qua dang ky webhook"
        return 0
    fi
    local domain
    domain="$(grep '^DOMAIN=' .env | cut -d= -f2-)"
    [ -n "$domain" ] || { warn "Thieu DOMAIN - bo qua webhook"; return 0; }
    log "Dang ky webhook Telegram cho ${domain}..."
    docker compose exec -T app python src/setup_telegram.py --url "https://${domain}" || \
        warn "Dang ky webhook loi - chay lai sau khi app healthy"
}

# ---------------------------------------------------------------------
# 5. Cron renew SSL
# ---------------------------------------------------------------------
setup_cron() {
    log "Cai cron tu gia han SSL (certbot container da tu renew moi 12h)"
    cat > /etc/cron.d/vn30-healthcheck <<'CRON'
# Kiem tra suc khoe stack moi 5 phut - tu restart container bi treo
*/5 * * * * cd /opt/vn30-bot && docker compose ps --status exited | grep -q . && docker compose up -d >> /var/log/vn30-healthcheck.log 2>&1
CRON
    chmod 644 /etc/cron.d/vn30-healthcheck
    log "Da cai /etc/cron.d/vn30-healthcheck"
}

# ---------------------------------------------------------------------
main() {
    [ "$(id -u)" -eq 0 ] || { err "Can chay voi sudo"; exit 1; }
    install_docker
    setup_env
    start_stack
    setup_telegram
    setup_cron
    log ""
    log "========== HOAN TAT =========="
    log "Kiem tra:  docker compose ps"
    log "Logs:      docker compose logs -f bot"
    log "Trang web: https://$(grep '^DOMAIN=' .env | cut -d= -f2-)"
    log "Cai dat:   docs/OPERATIONS.md"
}

main "$@"
