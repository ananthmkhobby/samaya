#!/usr/bin/env bash
# READ-ONLY inventory of an existing Lightsail host. Changes nothing. Run before planning the pilot and paste the output
# into the deployment ticket. (REQUIREMENTS §18: inventory first; do not overwrite an existing proxy or stop other services.)
set -u
echo "== OS / arch";   . /etc/os-release 2>/dev/null && echo "$PRETTY_NAME"; uname -m
echo "== CPU / RAM / disk"; nproc; free -h 2>/dev/null | sed -n 1,2p; df -h / | tail -1
echo "== Docker";      docker --version 2>&1; docker compose version 2>&1
echo "== Containers";  docker ps --format 'table {{.Names}}\t{{.Image}}\t{{.Ports}}' 2>&1
echo "== Listening ports 80/443 and owners"; (ss -ltnp 2>/dev/null || netstat -ltnp 2>/dev/null) | grep -E ':(80|443)\b' || echo "nothing on 80/443"
echo "== Existing reverse proxy"; for p in nginx caddy apache2 httpd traefik haproxy; do systemctl is-active "$p" 2>/dev/null | sed "s/^/$p: /"; done
echo "== Docker networks"; docker network ls 2>&1
echo "== Firewall"; (sudo -n ufw status 2>/dev/null || echo "ufw: n/a (Lightsail firewall is configured in the console)")
echo "== Cron"; crontab -l 2>/dev/null | grep -v '^#' || echo "none"
echo "== Existing backups?"; ls -la /var/backups 2>/dev/null | head
echo "== Time sync / TZ"; timedatectl 2>/dev/null | sed -n 1,5p
