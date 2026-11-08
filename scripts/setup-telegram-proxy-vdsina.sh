#!/usr/bin/env bash
set -Eeuo pipefail
cloudru_ip="${1:-}"
test -n "$cloudru_ip" || { echo "Использование: sudo $0 CLOUDRU_PUBLIC_IP" >&2; exit 1; }
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y microsocks iptables
cat >/usr/local/sbin/rodnik-socks-firewall.sh <<EOF
#!/bin/sh
/usr/sbin/iptables -C INPUT -p tcp -s ${cloudru_ip} --dport 1081 -j ACCEPT 2>/dev/null || /usr/sbin/iptables -I INPUT 1 -p tcp -s ${cloudru_ip} --dport 1081 -j ACCEPT
/usr/sbin/iptables -C INPUT -p tcp --dport 1081 -j DROP 2>/dev/null || /usr/sbin/iptables -I INPUT 2 -p tcp --dport 1081 -j DROP
EOF
chmod 700 /usr/local/sbin/rodnik-socks-firewall.sh
cat >/etc/systemd/system/rodnik-socks.service <<'EOF'
[Unit]
Description=Rodnik private SOCKS5 proxy
After=network-online.target

[Service]
ExecStartPre=/usr/local/sbin/rodnik-socks-firewall.sh
ExecStart=/usr/bin/microsocks -i 0.0.0.0 -p 1081
Restart=always
RestartSec=2

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now rodnik-socks.service
systemctl --no-pager status rodnik-socks.service
