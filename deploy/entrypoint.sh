#!/bin/sh
# =====================================================================
# Entry point nginx + Let's Encrypt
#   NGINX_MODE=https (mặc định): cấp cert + dùng template default (SSL)
#   NGINX_MODE=http             : bỏ qua certbot + dùng template http-only
#                                 (dùng với Cloudflare Worker proxy)
# =====================================================================
set -e

DOMAIN="${DOMAIN:?Can dat DOMAIN trong .env}"
EMAIL="${CERTBOT_EMAIL:-admin@example.com}"
MODE="${NGINX_MODE:-https}"
CERT_DIR="/etc/letsencrypt/live/${DOMAIN}"

echo "[nginx] domain: ${DOMAIN} | mode: ${MODE}"

if [ "$MODE" = "http" ]; then
    echo "[nginx] che do HTTP-only (Cloudflare Worker terminate TLS) - bo qua certbot"
    TEMPLATE=/etc/nginx/templates/http-only.conf.template
else
    # --- Cap chung chi lan dau ---
    if [ ! -f "${CERT_DIR}/fullchain.pem" ]; then
        echo "[nginx] chua co chung chi - dang cap moi..."
        ACME_SERVER="${ACME_SERVER:-https://acme-v02.api.letsencrypt.org}"

        mkdir -p /var/www/certbot
        if certbot certonly \
            --webroot -w /var/www/certbot \
            --domain "${DOMAIN}" \
            --email "${EMAIL}" \
            --agree-tos \
            --non-interactive \
            --keep-until-expiring \
            --server "${ACME_SERVER}"; then
            echo "[nginx] cap chung chi thanh cong"
        else
            echo "[nginx] CAP CHUNG CHI THAT BAI."
            echo "[nginx]   Thu lai khi DNS da tro dung ve server nay."
            echo "[nginx]   Neu dung staging, dat ACME_SERVER=https://acme-staging-v02.api.letsencrypt.org"
        fi
    else
        echo "[nginx] da co chung chi tai ${CERT_DIR}"
    fi
    TEMPLATE=/etc/nginx/templates/default.conf.template
fi

# --- Sinh cau hinh nginx tu template ---
if [ -f "$TEMPLATE" ] && [ ! -f /etc/nginx/conf.d/default.conf ]; then
    echo "[nginx] sinh cau hinh tu $(basename "$TEMPLATE")..."
    envsubst '${DOMAIN}' < "$TEMPLATE" > /etc/nginx/conf.d/default.conf
fi

# --- Kiem tra cau hinh truoc khi chay ---
nginx -t

echo "[nginx] khoi dong"
exec "$@"
