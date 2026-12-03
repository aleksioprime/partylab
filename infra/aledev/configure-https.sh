#!/usr/bin/env bash
# Первый запуск после переключения DNS. Certbot сохраняет параметры продления.
set -euo pipefail
domain=partylab.aledev.ru
site="/etc/nginx/sites-available/$domain"
enabled="/etc/nginx/sites-enabled/$domain"
admin=()
if [[ $EUID -ne 0 ]]; then admin=(sudo -n); fi
if ! [[ -e "$site" ]]; then
    "${admin[@]}" install -m 0644 partylab.nginx.conf "$site"
fi
if ! [[ -e "$enabled" ]]; then
    "${admin[@]}" ln -s "$site" "$enabled"
fi
"${admin[@]}" nginx -t
"${admin[@]}" systemctl reload nginx
"${admin[@]}" certbot --nginx --non-interactive --agree-tos \
    --register-unsafely-without-email --redirect --keep-until-expiring -d "$domain"
curl -fsS --resolve "$domain:443:127.0.0.1" "https://$domain/healthz"
