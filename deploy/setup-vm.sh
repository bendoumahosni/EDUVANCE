#!/bin/sh
# Prépare une VM Ubuntu 24.04 : Docker Engine et le plugin compose, depuis le
# dépôt apt officiel de Docker. À lancer une fois :  sudo sh deploy/setup-vm.sh
set -eu

if [ "$(id -u)" -ne 0 ]; then
  echo "À lancer avec sudo." >&2
  exit 1
fi

apt-get update
apt-get install -y ca-certificates curl git
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc
. /etc/os-release
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] \
https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
  > /etc/apt/sources.list.d/docker.list
apt-get update
apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin \
  docker-compose-plugin

# L'utilisateur qui a lancé sudo peut utiliser docker sans sudo (reconnexion).
if [ -n "${SUDO_USER:-}" ]; then
  usermod -aG docker "$SUDO_USER"
fi

# Échange de 2 Go : le build de l'image (Node puis Python) dépasse parfois la RAM.
if ! swapon --show | grep -q /swapfile; then
  fallocate -l 2G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  echo "/swapfile none swap sw 0 0" >> /etc/fstab
fi

docker --version
docker compose version
echo "Docker est prêt. Déconnecte-toi puis reconnecte-toi pour l'utiliser sans sudo."
