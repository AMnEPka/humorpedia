#!/usr/bin/env bash
# Use only after a NEW independent deploy SSH key connection has succeeded.
set -Eeuo pipefail
[[ $EUID == 0 ]] || { echo 'Run as root on the VPS' >&2; exit 1; }
[[ ${1:-} == --confirmed-deploy-key-access ]] || { echo 'First confirm a new deploy SSH key connection, then pass --confirmed-deploy-key-access' >&2; exit 1; }
test -s /home/deploy/.ssh/authorized_keys
[[ $(stat -c %U /home/deploy/.ssh/authorized_keys) == deploy ]] || { echo 'Unexpected authorized_keys owner' >&2; exit 1; }
cat > /etc/ssh/sshd_config.d/00-humorpedia-test.conf <<'EOF'
PubkeyAuthentication yes
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
MaxAuthTries 3
AllowUsers deploy
EOF
chmod 0644 /etc/ssh/sshd_config.d/00-humorpedia-test.conf
/usr/sbin/sshd -t
systemctl reload ssh
ufw default deny incoming
ufw default allow outgoing
ufw limit 22/tcp
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable
ufw status
echo 'Verify another deploy SSH connection before closing the current session.'
