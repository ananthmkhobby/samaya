#!/usr/bin/env bash
# One-time host preparation for a fresh Ubuntu 22.04/24.04 Lightsail instance. Run as a sudo-capable user, once.
#   curl/scp this file to the instance, then:  sudo bash lightsail_setup.sh
# Idempotent and additive: installs Docker (official apt repo), creates the `deploy` user and /opt/samaya, adds swap if the
# host has none, enables unattended security upgrades, and sets a host firewall. It does NOT touch existing containers,
# proxies or data - run infra/inventory.sh first if this host already runs something.
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "run with sudo"; exit 1; }
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y ca-certificates curl gnupg ufw git unattended-upgrades fail2ban age
# awscli is not an apt package on Ubuntu 24.04; install the official build via snap (used only for S3 backups)
command -v aws >/dev/null || snap install aws-cli --classic || echo "WARN: aws-cli not installed; install it before enabling S3 backups"

if ! command -v docker >/dev/null; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" > /etc/apt/sources.list.d/docker.list
  apt-get update -y
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
systemctl enable --now docker

id deploy &>/dev/null || useradd -m -s /bin/bash deploy
usermod -aG docker deploy
mkdir -p /opt/samaya /var/backups/samaya && chown deploy: /opt/samaya /var/backups/samaya && chmod 700 /var/backups/samaya
# copy your SSH key to the deploy user so you can log in as deploy
if [[ -f ~/.ssh/authorized_keys && ! -f /home/deploy/.ssh/authorized_keys ]]; then
  install -d -m 700 -o deploy -g deploy /home/deploy/.ssh && cp ~/.ssh/authorized_keys /home/deploy/.ssh/ && chown deploy: /home/deploy/.ssh/authorized_keys && chmod 600 /home/deploy/.ssh/authorized_keys
fi

# swap: image builds need headroom on 1-2 GB hosts
if ! swapon --show | grep -q .; then
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  grep -q '/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

# Docker daemon: rotate container logs so the disk cannot fill
[[ -f /etc/docker/daemon.json ]] || { echo '{"log-driver":"json-file","log-opts":{"max-size":"10m","max-file":"5"}}' > /etc/docker/daemon.json; systemctl restart docker; }

dpkg-reconfigure -f noninteractive unattended-upgrades || true
# Host firewall. NOTE: Docker publishes ports via iptables and can bypass ufw - the LIGHTSAIL NETWORKING FIREWALL is the real control
# (allow 80/443 from anywhere, 22 only from your IP). This ufw layer is defence in depth.
ufw allow OpenSSH >/dev/null; ufw allow 80/tcp >/dev/null; ufw allow 443 >/dev/null
ufw --force enable
systemctl enable --now fail2ban
echo "Host ready. Log in as deploy, clone/copy the project into /opt/samaya, then follow docs/DEPLOY_LIGHTSAIL.md section 5."
