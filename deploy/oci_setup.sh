#!/usr/bin/env bash
# =====================================================================
# Cai dat bot VN30F1M Supertrend len Oracle Cloud Always Free
#
#   sudo bash deploy/oci_setup.sh
#
# Oracle Always Free: 2 OCPU / 12GB RAM / 200GB disk — mien phi VINH VIEN.
# Chay duoc ca 5 container: app + bot + notify + postgres + redis (+ nginx).
#
# Script nay:
#   1. Cai Docker + compose plugin + utility
#   2. Tao .env tu .env.example, sinh secret ngau nhien
#   3. Build & start toan bo stack
#   4. Đang ky webhook Telegram
#   5. Cai cron healthcheck
#   6. Bao cao trang thai + huong dan SSL/domain
#
# KHONG can domain: web van chay o http://IP:8000
# (Google OAuth yeu cau HTTPS -> xem docs/FREE_DEPLOY.md)
# =====================================================================
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/vn30-bot}"
REPO_URL="${REPO_URL:-https://github.com/Sper-il/bot.git}"
BRANCH="${BRANCH:-main}"

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; CYAN='\033[0;36m'; NC='\033[0m'
log()  { echo -e "${GREEN}[oci]${NC} $*"; }
warn() { echo -e "${YELLOW}[warn]${NC} $*"; }
err()  { echo -e "${RED}[error]${NC} $*"; }
info() { echo -e "${CYAN}[info]${NC} $*"; }

# ---------------------------------------------------------------------
# 0. Check moi truong
# ---------------------------------------------------------------------
check_env() {
    [ "$(id -u)" -eq 0 ] || { err "Can chay voi sudo"; exit 1; }
    if ! command -v apt-get >/dev/null 2>&1; then
        err "Script nay chi ho tro Ubuntu/Debian. Oracle Always Free dung Ubuntu 24.04."
        exit 1
    fi
    log "OS: $(. /etc/os-release && echo "$PRETTY_NAME")"
    log "RAM: $(free -g | awk '/^Mem:/{print $2}') GB | CPU: $(nproc) core"
    # Can it nhat 2GB RAM
    local ram
    ram="$(free -m | awk '/^Mem:/{print $2}')"
    if [ "$ram" -lt 1800 ]; then
        warn "RAM chi ${ram}MB - nen dung shape co it nhat 2GB (A1.Flex 2 OCPU / 12GB)"
    fi
}

# ---------------------------------------------------------------------
# 1. Docker
# ---------------------------------------------------------------------
install_docker() {
    if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
        log "Docker da co: $(docker --version)"
        return 0
    fi
    log "Cai Docker..."
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -y -qq
    apt-get install -y -qq curl ca-certificates git >/dev/null
    curl -fsSL https://get.docker.com | sh >/dev/null 2>&1
    systemctl enable --now docker
    if ! docker compose version >/dev/null 2>&1; then
        warn "Thieu compose plugin - cai docker-compose-v2"
        apt-get install -y -qq docker-compose-v2 || apt-get install -y -qq docker-compose-plugin
    fi
    usermod -aG docker "${SUDO_USER:-$USER}" 2>/dev/null || true
    log "Docker: $(docker --version)"
}

# ---------------------------------------------------------------------
# 2. Source code
# ---------------------------------------------------------------------
fetch_code() {
    if [ -d "$APP_DIR/.git" ]; then
        log "Cap nhat code tu git..."
        cd "$APP_DIR"
        git fetch --all --tags --prune
        git checkout "$BRANCH"
        git pull --ff-only origin "$BRANCH" || warn "Pull that bai - dung code hien tai"
    else
        log "Clone repo vao ${APP_DIR}..."
        mkdir -p "$(dirname "$APP_DIR")"
        if [ -d "$APP_DIR" ]; then
            log "Thu muc da ton tai, giu lai .env neu co"
            cd "$APP_DIR" || exit 1
            git init -q 2>/dev/null || true
        else
            git clone --depth 1 -b "$BRANCH" "$REPO_URL" "$APP_DIR"
            cd "$APP_DIR"
        fi
    fi
    log "Code tai: $(git rev-parse --short HEAD 2>/dev/null || echo '?')"
}

# ---------------------------------------------------------------------
# 3. .env
# ---------------------------------------------------------------------
setup_env() {
    cd "$APP_DIR"
    [ -f .env.example ] || { err "Thieu .env.example"; exit 1; }

    if [ ! -f .env ]; then
        cp .env.example .env
        log "Da tao .env tu .env.example"
    else
        log ".env da ton tai - giu nguyen"
    fi

    # Sinh gia tri ngau nhien cho cac bien bi trong
    set_if_empty() {
        local key="$1" val="$2"
        if ! grep -q "^${key}=..*" .env; then
            sed -i "s|^${key}=.*|${key}=${val}|" .env
            log "Da sinh ${key}"
        fi
    }
    set_if_empty POSTGRES_PASSWORD "$(head -c 24 /dev/urandom | base64 | tr -d '/+=' | head -c 24)"
    set_if_empty SECRET_KEY     "$(head -c 48 /dev/urandom | base64 | tr -d '/+=' | head -c 48)"

    # Tu dong suy ra DATABASE_URL tu POSTGRES_*
    if ! grep -q '^DATABASE_URL=..*' .env; then
        local pu pp pd
        pu="$(grep '^POSTGRES_USER=' .env | cut -d= -f2- | tr -d '"'"'"' ')"
        pp="$(grep '^POSTGRES_PASSWORD=' .env | cut -d= -f2- | tr -d '"'"'"' ')"
        pd="$(grep '^POSTGRES_DB=' .env | cut -d= -f2- | tr -d '"'"'"' ')"
        sed -i "s|^DATABASE_URL=.*|DATABASE_URL=postgresql://${pu:-vn30}:${pp}@db:5432/${pd:-vn30bot}|" .env
        log "Da suy ra DATABASE_URL"
    fi

    # Bot luon chay 24/7 -> dung source FireAnt
    sed -i "s|^BOT_SOURCE=.*|BOT_SOURCE=fireant|" .env
    # Worker chay trong container rieng (da co san trong compose)
    if grep -q '^WORKER_SEPARATE=' .env; then
        sed -i "s|^WORKER_SEPARATE=.*|WORKER_SEPARATE=1|" .env
    fi

    # Tu dong nhat DOMAIN/BASE_URL theo IP may (neu user chua doi)
    local ip
    ip="$(curl -s --max-time 8 ifconfig.me || hostname -I | awk '{print $1}')"
    if grep -q '^DOMAIN=.*example.com' .env || [ -z "$(grep '^DOMAIN=' .env | cut -d= -f2-)" ]; then
        sed -i "s|^DOMAIN=.*|DOMAIN=${ip}|" .env
        log "DOMAIN -> ${ip} (doi sang domain that khi bi domain + SSL)"
    fi
    if grep -q '^BASE_URL=.*example.com' .env || [ -z "$(grep '^BASE_URL=' .env | cut -d= -f2-)" ]; then
        sed -i "s|^BASE_URL=.*|BASE_URL=http://${ip}:8000|" .env
        log "BASE_URL -> http://${ip}:8000"
    fi

    echo ""
    log "--- Gia tri can sua trong ${APP_DIR}/.env ---"
    warn "TELEGRAM_BOT_TOKEN   : $(grep '^TELEGRAM_BOT_TOKEN=' .env | cut -d= -f2- | cut -c1-12)...  (bat buoc)"
    warn "GOOGLE_CLIENT_ID     : $(grep '^GOOGLE_CLIENT_ID=' .env | cut -d= -f2- | cut -c1-12)...  (bat buoc cho OAuth)"
    warn "GOOGLE_CLIENT_SECRET : $(grep '^GOOGLE_CLIENT_SECRET=' .env | cut -d= -f2- | cut -c1-12)...  (bat buoc cho OAuth)"
    warn "SMTP_USER / SMTP_PASS : (bat buoc neu gui email)"
    echo ""
}

# ---------------------------------------------------------------------
# 4. Build & start
# ---------------------------------------------------------------------
start_stack() {
    cd "$APP_DIR"
    log "Build image (co the lau 3-6 phut)..."
    docker compose build
    log "Khoi dong stack..."
    docker compose up -d
    log "Dang cho container healthy..."
    local i
    for i in $(seq 1 30); do
        sleep 5
        if docker compose ps --status running --services 2>/dev/null | grep -q '^app$'; then
            log "Stack da len (${i} x 5s)"
            break
        fi
    done
    docker compose ps
}

# ---------------------------------------------------------------------
# 5. Webhook Telegram
# ---------------------------------------------------------------------
setup_telegram() {
    cd "$APP_DIR"
    grep -q '^TELEGRAM_BOT_TOKEN=..*' .env || { warn "Chua co TELEGRAM_BOT_TOKEN - bo qua"; return 0; }
    local domain
    domain="$(grep '^DOMAIN=' .env | cut -d= -f2- | tr -d '"'"'"' ')"
    [ -n "$domain" ] || { warn "Thieu DOMAIN"; return 0; }
    log "Dang ky webhook Telegram cho ${domain}..."
    sleep 15
    docker compose exec -T app python src/setup_telegram.py --url "https://${domain}" 2>&1 | tail -6 || \
        docker compose exec -T app python src/setup_telegram.py --url "http://${domain}:8000" 2>&1 | tail -6 || \
        warn "Dang ky webhook that bai - chay lai sau khi app healthy"
}

# ---------------------------------------------------------------------
# 6. Cron
# ---------------------------------------------------------------------
setup_cron() {
    cat > /etc/cron.d/vn30-healthcheck <<CRON
# Tu restart container bi treo - moi 5 phut
*/5 * * * * cd ${APP_DIR} && docker compose up -d --remove-orphans >> /var/log/vn30-healthcheck.log 2>&1
CRON
    chmod 644 /etc/cron.d/vn30-healthcheck
    log "Da cai cron healthcheck"
}

# ---------------------------------------------------------------------
# 7. Bao cao
# ---------------------------------------------------------------------
report() {
    cd "$APP_DIR"
    local ip
    ip="$(curl -s --max-time 8 ifconfig.me || hostname -I | awk '{print $1}')"
    echo ""
    echo "=============================================================="
    echo "  HOAN TAT - BOT DA CHAY TREN ORACLE CLOUD"
    echo "=============================================================="
    echo ""
    echo "  Web (HTTP)  : http://${ip}:8000"
    echo "  Health      : http://${ip}:8000/healthz"
    echo "  Logs bot    : cd ${APP_DIR} && docker compose logs -f bot"
    echo "  Logs web    : cd ${APP_DIR} && docker compose logs -f app"
    echo "  Restart     : cd ${APP_DIR} && docker compose restart"
    echo "  Stop        : cd ${APP_DIR} && docker compose down"
    echo ""
    echo "  --- Cac buoc con lai ---"
    echo "  1. Sua ${APP_DIR}/.env (token, OAuth, SMTP) roi: docker compose up -d --force-recreate"
    echo "  2. Tao domain that (Cloudflare/Hetzner) tro ve IP ${ip}"
    echo "  3. Khi co domain: doi DOMAIN + BASE_URL, them redirect URI OAuth"
    echo "  4. Bao cao tai docs/OPERATIONS.md"
    echo "=============================================================="
}

main() {
    check_env
    install_docker
    fetch_code
    setup_env
    start_stack
    setup_telegram
    setup_cron
    report
}

main "$@"
