# =====================================================================
# Nginx + Let's Encrypt cho bot VN30F1M Supertrend
# Image này:
#   1. Tạo chứng chỉ SSL lần đầu (nếu chưa có) bằng certbot --webroot
#   2. Sinh cấu hình nginx từ template + biến $DOMAIN
#   3. Chạy nginx
# =====================================================================
FROM nginx:1.27-alpine

RUN apk add --no-cache certbot curl

# Thư mục webroot cho ACME http-01 challenge
RUN mkdir -p /var/www/certbot /etc/nginx/templates /deploy/certbot

COPY nginx/ /etc/nginx/templates/
COPY certbot/ /deploy/certbot/
COPY entrypoint.sh /entrypoint.sh

RUN chmod +x /entrypoint.sh

EXPOSE 80 443

ENTRYPOINT ["/entrypoint.sh"]
CMD ["nginx", "-g", "daemon off;"]