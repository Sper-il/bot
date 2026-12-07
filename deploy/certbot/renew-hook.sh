#!/bin/sh
# Hook sau khi certbot gia han chung chi -> reload nginx
set -e
echo "[certbot] chung chi da gia han -> reload nginx"
docker exec vn30-nginx nginx -s reload 2>/dev/null || \
  docker compose -f /opt/vn30-bot/docker-compose.yml exec -T nginx nginx -s reload || \
  echo "[certbot] khong reload duoc nginx (thu lai lan sau)"
