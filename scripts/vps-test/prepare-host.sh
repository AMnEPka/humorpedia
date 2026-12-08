#!/usr/bin/env bash
# Run only on the approved VPS, as root. Does not change SSH/firewall or start the app.
set -Eeuo pipefail
umask 077
PUBLIC_IP=${1:?Usage: sudo bash prepare-host.sh PUBLIC_IP RELEASE_ID}
RELEASE_ID=${2:?Specify the image release tag}
STACK=/home/deploy/humorpedia-test
[[ $EUID == 0 ]] || { echo 'Run as root' >&2; exit 1; }
[[ $PUBLIC_IP == 77.105.139.231 ]] || { echo 'Unexpected VPS address' >&2; exit 1; }
[[ $RELEASE_ID =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,100}$ ]] || { echo 'Invalid release tag' >&2; exit 1; }
. /etc/os-release
[[ $ID == ubuntu && $VERSION_ID == 26.04 ]] || { echo 'Expected Ubuntu 26.04' >&2; exit 1; }
ip -4 address show | grep -Fq "${PUBLIC_IP}/" || { echo 'The approved IP is not assigned to this host' >&2; exit 1; }
id deploy >/dev/null

export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y --no-install-recommends ca-certificates curl openssl nginx python3-venv ufw docker.io docker-compose-v2
systemctl enable --now docker nginx
if [[ ! -x /opt/humorpedia-certbot/bin/certbot ]]; then
    python3 -m venv /opt/humorpedia-certbot
fi
/opt/humorpedia-certbot/bin/pip install --disable-pip-version-check 'certbot==5.8.0'

if ! swapon --noheadings --show=NAME | grep -q .; then
    [[ ! -e /swapfile ]] || { echo 'Existing inactive /swapfile requires inspection' >&2; exit 1; }
    fallocate -l 1G /swapfile
    chmod 600 /swapfile
    mkswap /swapfile >/dev/null
    swapon /swapfile
    grep -qE '^/swapfile[[:space:]]' /etc/fstab || printf '/swapfile none swap sw 0 0\n' >> /etc/fstab
fi
printf 'vm.swappiness=10\n' > /etc/sysctl.d/90-humorpedia-swap.conf
sysctl -q -p /etc/sysctl.d/90-humorpedia-swap.conf

install -d -m 0750 -o deploy -g deploy "$STACK"
install -d -m 0700 "$STACK/data" "$STACK/data/mongodb" "$STACK/data/uploads" "$STACK/data/images" "$STACK/data/imported-images" "$STACK/data/backups"
install -d -m 0755 /var/www/humorpedia-acme /var/www/humorpedia-acme/.well-known /var/www/humorpedia-acme/.well-known/acme-challenge
export PUBLIC_IP RELEASE_ID STACK
python3 - <<'PY'
import os, secrets
from pathlib import Path
p = Path(os.environ['STACK']) / '.env'
if p.exists():
    raise SystemExit('Existing .env preserved; inspect the release tag separately')
values = {
    'COMPOSE_PROJECT_NAME': 'humorpedia-test',
    'RELEASE_ID': os.environ['RELEASE_ID'],
    'PUBLIC_IP': os.environ['PUBLIC_IP'],
    'DB_NAME': 'humorpedia',
    'MONGO_INITDB_ROOT_USERNAME': 'humorpedia_root',
    'MONGO_INITDB_ROOT_PASSWORD': secrets.token_hex(32),
    'MONGO_APP_USER': 'humorpedia_app',
    'MONGO_APP_PASSWORD': secrets.token_hex(32),
    'JWT_SECRET': secrets.token_hex(64),
}
with p.open('x', encoding='utf-8') as f:
    f.write(''.join(f'{k}={v}\n' for k, v in values.items()))
p.chmod(0o600)
PY
chown deploy:deploy "$STACK/.env"
echo 'Host dependencies, swap and private .env prepared. App, SSH and UFW unchanged.'
