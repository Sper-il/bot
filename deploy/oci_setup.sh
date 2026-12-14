#!/usr/bin/env bash
# =====================================================================
# Cài đặt bot VN30F1M Supertrend lên Oracle Cloud Always Free
#
#   sudo bash deploy/oci_setup.sh
#
# Oracle Always Free: 2 OCPU / 12GB RAM / 200GB disk — MIỄN PHÍ VĨNH VIỄN.
# Chạy đủ 5 container: app + bot + notify + postgres + redis (+ nginx).
#
# Script này:
#   1. Cài Docker + compose plugin + utility
#   2. Clone/update code, tạo .env từ .env.example, sinh secret ngẫu nhiên
#   3. Tự nhận diện chế độ URL:
#        - Có DOMAIN thật  -> nginx + Let's Encrypt (HTTPS trực tiếp)
#        - Không có domain -> nginx HTTP-only + hướng dẫn Cloudflare Worker
#          (URL https://<worker>.<account>.workers.dev cố định, 0 đồng)
#   4. Build & start toàn bộ stack
#   5. Đăng ký webhook Telegram
#   6. Cài cron healthcheck
#   7. Báo cáo trạng thái + các bước còn lại
#
# Tài liệu đầy đủ: docs/ORACLE_DEPLOY.md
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

env_get() {
    # env_get KEY [default] — đọc giá trị từ .env (bỏ quote)
    local key="$1" def="${2:-}" v
    v="$(grep -E "^${key}=" "${APP_DIR}/.env" 2>/dev/null | tail -1 | cut -d= -f2- || true)"
    v="${v%\"}"; v="${v#\"}"; v="${v%\'}"; v="${v#\'}"
    printf '%s' "${v:-$def}"
}

env_set() {
    local key="$1" val="$2" f="${APP_DIR}/.env"
    if grep -qE "^${key}=" "$f"; then
        sed -i "s|^${key}=.*|${key}=${val}|" "$f"
    else
        printf '%s=%s\n' "$key" "$val" >> "$f"
    fi
}

# ---------------------------------------------------------------------
# 0. Check môi trường
# ---------------------------------------------------------------------
check_env() {
    [ "$(id -u)" -eq 0 ] || { err "Cần chạy với sudo"; exit 1; }
    if ! command -v apt-get >/dev/null 2>&1; then
        err "Script này chỉ hỗ trợ Ubuntu/Debian. Oracle Always Free dùng Ubuntu 24.04."
        exit 1
    fi
    log "OS: $(. /etc/os-release && echo "$PRETTY_NAME")"
    log "RAM: $(free -g | awk '/^Mem:/{print $2}') GB | CPU: $(nproc) core"
    local ram
    ram="$(free -m | awk '/^Mem:/{print $2}')"
    if [ "$ram" -lt 1800 ]; then
        warn "RAM chỉ ${ram}MB - nên dùng shape A1.Flex 2 OCPU / 12GB"
    fi
}

# ---------------------------------------------------------------------
# 1. Docker
# ---------------------------------------------------------------------
install_docker() {
    if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
        log "Docker đã có: $(docker --version)"
        return 0
    fi
    log "Cài Docker..."
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -y -qq
    apt-get install -y -qq curl ca-certificates git >/dev/null
    curl -fsSL https://get.docker.com | sh >/dev/null 2>&1
    systemctl enable --now docker
    if ! docker compose version >/dev/null 2>&1; then
        warn "Thiếu compose plugin - cài docker-compose-v2"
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
        log "Cập nhật code từ git..."
        cd "$APP_DIR"
        git fetch --all --tags --prune || warn "Fetch thất bại - dùng code hiện tại"
        git checkout "$BRANCH" 2>/dev/null || true
        git pull --ff-only origin "$BRANCH" || warn "Pull thất bại - dùng code hiện tại"
    else
        log "Clone repo vào ${APP_DIR}..."
        mkdir -p "$(dirname "$APP_DIR")"
        if [ -d "$APP_DIR" ]; then
            warn "Thư mục đã tồn tại nhưng không phải git repo: $APP_DIR"
            warn "Hãy xóa hoặc chọn APP_DIR khác."
            exit 1
        fi
        git clone --depth 1 -b "$BRANCH" "$REPO_URL" "$APP_DIR"
        cd "$APP_DIR"
    fi
    log "Code tại: $(git rev-parse --short HEAD 2>/dev/null || echo '?')"
}

# ---------------------------------------------------------------------
# 3. .env
# ---------------------------------------------------------------------
setup_env() {
    cd "$APP_DIR"
    [ -f .env.example ] || { err "Thiếu .env.example"; exit 1; }

    if [ ! -f .env ]; then
        cp .env.example .env
        log "Đã tạo .env từ .env.example"
    else
        log ".env đã tồn tại - giữ nguyên"
    fi

    # Sinh giá trị ngẫu nhiên cho các biến bị trống
    set_if_empty() {
        local key="$1" val="$2"
        if ! grep -q "^${key}=..*" .env; then
            env_set "$key" "$val"
            log "Đã sinh ${key}"
        fi
    }
    set_if_empty POSTGRES_PASSWORD "$(head -c 24 /dev/urandom | base64 | tr -d '/+=' | head -c 24)"
    set_if_empty SECRET_KEY     "$(head -c 48 /dev/urandom | base64 | tr -d '/+=' | head -c 48)"
    set_if_empty TELEGRAM_WEBHOOK_SECRET "$(head -c 24 /dev/urandom | base64 | tr -d '/+=' | head -c 24)"

    # Tự động suy DATABASE_URL từ POSTGRES_*
    if ! grep -q '^DATABASE_URL=..*' .env; then
        local pu pp pd
        pu="$(env_get POSTGRES_USER vn30)"
        pp="$(env_get POSTGRES_PASSWORD)"
        pd="$(env_get POSTGRES_DB vn30bot)"
        env_set DATABASE_URL "postgresql://${pu}:${pp}@db:5432/${pd}"
        log "Đã suy ra DATABASE_URL"
    fi

    # Bot luôn chạy 24/7 -> dùng FireAnt; worker riêng
    env_set BOT_SOURCE fireant
    env_set WORKER_SEPARATE 1

    # Nhận diện IP public của VM
    local ip
    ip="$(curl -s --max-time 8 ifconfig.me || curl -s --max-time 8 icanhazip.com || hostname -I | awk '{print $1}')"
    [ -n "$ip" ] || ip="127.0.0.1"

    # --- Quyết định chế độ URL ---
    # Nếu DOMAIN là domain thật (không phải IP, không phải example.com) -> dùng HTTPS trực tiếp.
    # Ngược lại -> dùng Cloudflare Worker proxy: BASE_URL = https://<worker>.<account>.workers.dev
    local domain base use_worker=0
    domain="$(env_get DOMAIN)"
    base="$(env_get BASE_URL)"

    if [ -n "${PUBLIC_URL:-}" ]; then
        # Cho phép truyền PUBLIC_URL khi chạy script (URL Worker cố định)
        env_set DOMAIN "$(printf '%s' "$PUBLIC_URL" | sed -E 's#^https?://##; s#/.*$##')"
        env_set BASE_URL "$PUBLIC_URL"
        env_set GOOGLE_REDIRECT_URI "${PUBLIC_URL%/}/auth/google/callback"
        env_set NGINX_MODE http
        use_worker=1
        log "Dùng PUBLIC_URL từ biến môi trường: ${PUBLIC_URL}"
    elif [[ "$domain" == *example.com* ]] || [ -z "$domain" ] || [[ "$domain" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
        # Không có domain thật: nginx HTTP-only + Cloudflare Worker term TLS
        env_set DOMAIN "$ip"
        if [[ "$base" == *example.com* ]] || [ -z "$base" ]; then
            env_set BASE_URL "http://${ip}:8000"
        fi
        env_set NGINX_MODE http
        use_worker=1
        log "Không có domain thật -> dùng IP ${ip} (HTTP origin)."
        info "Khuyến nghị: cấu hình Cloudflare Worker để có HTTPS cố định (xem report)."
    else
        log "Domain thật phát hiện: ${domain} -> dùng nginx + Let's Encrypt."
        env_set NGINX_MODE https
        if [[ "$base" == *example.com* ]] || [ -z "$base" ]; then
            env_set BASE_URL "https://${domain}"
        fi
        env_set GOOGLE_REDIRECT_URI "$(env_get BASE_URL)/auth/google/callback"
    fi

    export DEPLOY_USE_WORKER="$use_worker"

    echo ""
    log "--- Giá trị cần kiểm tra trong ${APP_DIR}/.env ---"
    warn "TELEGRAM_BOT_TOKEN   : $(env_get TELEGRAM_BOT_TOKEN | cut -c1-12)...  (bắt buộc)"
    warn "GOOGLE_CLIENT_ID     : $(env_get GOOGLE_CLIENT_ID | cut -c1-12)...  (bắt buộc cho OAuth)"
    warn "GOOGLE_CLIENT_SECRET : $(env_get GOOGLE_CLIENT_SECRET | cut -c1-12)...  (bắt buộc cho OAuth)"
    warn "SMTP_USER / SMTP_PASS : (bắt buộc nếu gửi email)"
    echo ""
}

# ---------------------------------------------------------------------
# 4. Build & start
# ---------------------------------------------------------------------
start_stack() {
    cd "$APP_DIR"
    log "Build image (có thể lâu 3-6 phút)..."
    docker compose build
    log "Khởi động stack..."
    docker compose up -d
    log "Đang chờ container healthy..."
    local i
    for i in $(seq 1 30); do
        sleep 5
        if docker compose ps --status running --services 2>/dev/null | grep -q '^app$'; then
            log "Stack đã lên (${i} x 5s)"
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
    grep -q '^TELEGRAM_BOT_TOKEN=..*' .env || { warn "Chưa có TELEGRAM_BOT_TOKEN - bỏ qua"; return 0; }
    local url
    url="$(env_get BASE_URL)"
    [ -n "$url" ] || { warn "Thiếu BASE_URL"; return 0; }
    log "Đăng ký webhook Telegram cho ${url}..."
    sleep 10
    docker compose exec -T app python src/setup_telegram.py --url "${url}" 2>&1 | tail -6 || \
        warn "Đăng ký webhook thất bại - chạy lại sau khi app healthy"
}

# ---------------------------------------------------------------------
# 6. Cron
# ---------------------------------------------------------------------
setup_cron() {
    cat > /etc/cron.d/vn30-healthcheck <<CRON
# Tự restart container bị treo - mỗi 5 phút
*/5 * * * * cd ${APP_DIR} && docker compose ps --status exited | grep -q . && docker compose up -d >> /var/log/vn30-healthcheck.log 2>&1
CRON
    chmod 644 /etc/cron.d/vn30-healthcheck
    log "Đã cài cron healthcheck"
}

# ---------------------------------------------------------------------
# 7. Báo cáo
# ---------------------------------------------------------------------
report() {
    cd "$APP_DIR"
    local ip base domain
    ip="$(curl -s --max-time 8 ifconfig.me || hostname -I | awk '{print $1}')"
    base="$(env_get BASE_URL)"
    domain="$(env_get DOMAIN)"

    echo ""
    echo "=============================================================="
    echo "  HOAN TAT - BOT DA CHAY TREN ORACLE CLOUD ALWAYS FREE"
    echo "=============================================================="
    echo ""
    echo "  Web (HTTP origin) : http://${ip}:8000"
    echo "  Health            : http://${ip}:8000/healthz"
    echo "  BASE_URL hien tai : ${base}"
    echo "  Logs bot          : cd ${APP_DIR} && docker compose logs -f bot"
    echo "  Logs web          : cd ${APP_DIR} && docker compose logs -f app"
    echo "  Restart           : cd ${APP_DIR} && docker compose restart"
    echo "  Stop              : cd ${APP_DIR} && docker compose down"
    echo ""
    echo "  --- URL HTTPS CO DINH, 0 DONG (khong can mua domain) ---"
    echo "  1. Cloudflare Dashboard -> Workers & Pages -> Create Worker."
    echo "  2. Paste noi dung: ${APP_DIR}/deploy/cloudflare/worker.js"
    echo "     -> dòng ORIGIN = http://${ip}:8000"
    echo "  3. Deploy. Worker se co URL: https://<worker>.<account>.workers.dev"
    echo "  4. Chay lai: sudo PUBLIC_URL=https://<worker>.<account>.workers.dev bash deploy/oci_setup.sh"
    echo "  5. Cap nhat Google OAuth redirect URI = <PUBLIC_URL>/auth/google/callback"
    echo "     (Cloudflare SEO chan SSL rieng -> origin chi can HTTP, khong can port 443)"
    echo ""
    echo "  --- Neu co domain rieng (HTTPS truc tiep, khong can Worker) ---"
    echo "  DOMAIN tro A ve ${ip}, sua DOMAIN + BASE_URL trong .env, chay lai script."
    echo "  nginx tu cap Let's Encrypt."
    echo ""
    echo "  Tai lieu chi tiet: docs/ORACLE_DEPLOY.md"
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
