#!/usr/bin/env bash
# Run bootstrap, then certificate, then HTTPS. Only the coordinator executes this.
set -Eeuo pipefail
umask 077
cd /home/deploy/humorpedia-test
[[ $EUID == 0 ]] || { echo 'Run as root on the VPS' >&2; exit 1; }
ACTION=${1:?Usage: sudo bash install-edge.sh bootstrap|certificate|https}
PUBLIC_IP=$(awk -F= '$1=="PUBLIC_IP" {print $2}' .env)
[[ $PUBLIC_IP == 77.105.139.231 ]] || { echo 'Unexpected public IP' >&2; exit 1; }
CERTBOT=/opt/humorpedia-certbot/bin/certbot
install_config() {
    sed "s/@@PUBLIC_IP@@/$PUBLIC_IP/g" "$1" > /etc/nginx/sites-available/humorpedia-test
    chmod 0644 /etc/nginx/sites-available/humorpedia-test
    ln -sfn /etc/nginx/sites-available/humorpedia-test /etc/nginx/sites-enabled/humorpedia-test
    if [[ -L /etc/nginx/sites-enabled/default ]]; then
        if [[ ! -e /etc/nginx/humorpedia-default-original.conf ]]; then
            cp -pL /etc/nginx/sites-enabled/default /etc/nginx/humorpedia-default-original.conf
            chmod 0600 /etc/nginx/humorpedia-default-original.conf
        fi
        unlink /etc/nginx/sites-enabled/default
    fi
    nginx -t
    systemctl reload nginx
}
case "$ACTION" in
    bootstrap)
        install -d -m 0755 /var/www/humorpedia-acme /var/www/humorpedia-acme/.well-known /var/www/humorpedia-acme/.well-known/acme-challenge
        printf 'humorpedia-acme-probe-v1\n' > /var/www/humorpedia-acme/.well-known/acme-challenge/humorpedia-probe
        chmod 0644 /var/www/humorpedia-acme/.well-known/acme-challenge/humorpedia-probe
        install_config host-bootstrap.conf
        ;;
    certificate)
        "$CERTBOT" certonly --non-interactive --agree-tos --register-unsafely-without-email \
            --webroot --webroot-path /var/www/humorpedia-acme --ip-address "$PUBLIC_IP" \
            --required-profile shortlived --cert-name humorpedia-test-ip
        openssl x509 -in /etc/letsencrypt/live/humorpedia-test-ip/cert.pem -noout -checkip "$PUBLIC_IP"
        openssl verify -CAfile /etc/ssl/certs/ca-certificates.crt \
            -untrusted /etc/letsencrypt/live/humorpedia-test-ip/chain.pem \
            /etc/letsencrypt/live/humorpedia-test-ip/cert.pem
        ;;
    https)
        test -s /etc/letsencrypt/live/humorpedia-test-ip/fullchain.pem
        install -m 0644 host-proxy.conf /etc/nginx/snippets/humorpedia-proxy.conf
        install_config host-https.conf
        install -d -m 0755 /etc/letsencrypt/renewal-hooks/deploy
        install -m 0755 renew-nginx.sh /etc/letsencrypt/renewal-hooks/deploy/20-humorpedia-nginx
        install -m 0644 humorpedia-certbot.service /etc/systemd/system/humorpedia-certbot.service
        install -m 0644 humorpedia-certbot.timer /etc/systemd/system/humorpedia-certbot.timer
        systemctl daemon-reload
        systemctl enable --now humorpedia-certbot.timer
        ;;
    *) echo 'Unknown action' >&2; exit 1 ;;
esac
