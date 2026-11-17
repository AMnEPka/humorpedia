#!/bin/sh
set -eu

# Only host nginx reaches the published loopback port. It overwrites X-Real-IP
# and X-Forwarded-Proto before proxying through the container's bridge gateway.
edge_ip=$(ip -4 route show default | awk '$1 == "default" && $2 == "via" { print $3; exit }')
if [ -z "$edge_ip" ]; then
    echo 'Cannot determine the IPv4 bridge gateway for host nginx' >&2
    exit 1
fi

sh /docker-entrypoint.d/40-public-html-mode.sh
config=/etc/nginx/conf.d/default.conf
if ! grep -Fq 'proxy_set_header X-Forwarded-Proto $scheme;' "$config"; then
    echo 'Missing protocol header in the generated public HTML gateway config' >&2
    exit 1
fi

cat > /etc/nginx/conf.d/00-edge-forwarding.conf <<EOF
set_real_ip_from $edge_ip;
real_ip_header X-Real-IP;
map "\$realip_remote_addr:\$http_x_forwarded_proto" \$edge_scheme {
    default \$scheme;
    "$edge_ip:https" https;
}
EOF
sed -i 's/proxy_set_header X-Forwarded-Proto \$scheme;/proxy_set_header X-Forwarded-Proto $edge_scheme;/' "$config"

exec "$@"
