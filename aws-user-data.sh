#!/bin/bash
# Arranque de la EC2 (Amazon Linux 2023): Docker + Compose, el repo y un
# servicio que en cada boot lee los secretos, calcula el dominio
# (<ip>.sslip.io) y levanta app + Caddy. Los secretos no viajan aqui: se leen
# del Parameter Store con el rol de la instancia.
set -euxo pipefail
exec > >(tee /var/log/tienda-ia.log) 2>&1

REPO="https://github.com/1samadhi/gestion-tienda-ia.git"
RAMA="aws"
DIR="/opt/tienda-ia"

# Swap: el build de la imagen (dependencias de CrewAI) pide memoria.
if [ ! -f /swapfile ]; then
  dd if=/dev/zero of=/swapfile bs=1M count=2048 && chmod 600 /swapfile
  mkswap /swapfile && swapon /swapfile && echo "/swapfile swap swap defaults 0 0" >> /etc/fstab
fi

dnf install -y git docker
systemctl enable --now docker
mkdir -p /usr/local/lib/docker/cli-plugins
curl -sSL https://github.com/docker/compose/releases/latest/download/docker-compose-linux-x86_64 \
  -o /usr/local/lib/docker/cli-plugins/docker-compose
chmod +x /usr/local/lib/docker/cli-plugins/docker-compose
# Docker de AL2023 viene sin buildx y `compose build` lo exige (>= 0.17).
BUILDX=$(curl -s https://api.github.com/repos/docker/buildx/releases/latest | grep -oP '"tag_name":\s*"\K[^"]+')
curl -sSL "https://github.com/docker/buildx/releases/download/$BUILDX/buildx-$BUILDX.linux-amd64" \
  -o /usr/local/lib/docker/cli-plugins/docker-buildx
chmod +x /usr/local/lib/docker/cli-plugins/docker-buildx

[ -d "$DIR/.git" ] || git clone --branch "$RAMA" "$REPO" "$DIR"
# root es el dueno: SSM corre como root y git rechaza repos de otro usuario
# («dubious ownership»); paso en una EC2 migrada del despliegue anterior.
chown -R root:root "$DIR"
git -C "$DIR" pull --ff-only

cat > /usr/local/bin/tienda-ia-arrancar <<'EOF'
#!/bin/bash
# Secretos frescos del Parameter Store, dominio segun la Elastic IP y compose arriba.
set -euo pipefail
DIR=/opt/tienda-ia
TOKEN=$(curl -s -X PUT http://169.254.169.254/latest/api/token -H "X-aws-ec2-metadata-token-ttl-seconds: 600")
md(){ curl -s -H "X-aws-ec2-metadata-token: $TOKEN" "http://169.254.169.254/latest/meta-data/$1"; }
REGION=$(md placement/region)
# El script de despliegue asocia la Elastic IP cuando la instancia ya corre: hasta
# 10 min de espera para no armar el dominio con la IP efimera del primer arranque.
for _ in $(seq 1 60); do
  IP=$(md public-ipv4)
  EIP=$(aws ec2 describe-addresses --region "$REGION" --filters Name=tag:Name,Values=tienda-ia \
          --query 'Addresses[0].PublicIp' --output text 2>/dev/null || echo None)
  [ "$IP" = "$EIP" ] && break
  sleep 10
done
parametro(){ aws ssm get-parameter --region "$REGION" --name "$1" --with-decryption --query Parameter.Value --output text; }
umask 077
{
  echo "GROQ_API_KEY=$(parametro /tienda-ia/GROQ_API_KEY)"
  echo "DUENO_CLAVE_HASH=$(parametro /tienda-ia/DUENO_CLAVE_HASH)"
  echo "MEMORIA_CREW=false"
  echo "LANGSMITH_TRACING=false"
} > "$DIR/.env"
export DOMINIO="${IP//./-}.sslip.io"
cd "$DIR"
# --env-file /dev/null: el .env es de la app (format: raw en el compose), no del compose.
docker compose --env-file /dev/null up -d --build
echo "tienda-ia arriba en https://$DOMINIO"
EOF
chmod 700 /usr/local/bin/tienda-ia-arrancar

cat > /etc/systemd/system/tienda-ia.service <<'EOF'
[Unit]
Description=Gestion de Tienda IA (docker compose: app + Caddy)
After=docker.service network-online.target
Requires=docker.service
Wants=network-online.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/local/bin/tienda-ia-arrancar
ExecStop=/usr/bin/docker compose -f /opt/tienda-ia/docker-compose.yml stop
TimeoutStartSec=2400

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now tienda-ia
