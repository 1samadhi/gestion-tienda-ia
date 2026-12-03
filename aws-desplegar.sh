#!/usr/bin/env bash
# Despliegue en un AWS Learner Lab: una EC2 con Docker Compose (app + Caddy).
#
#   ./aws-desplegar.sh                       simula: muestra lo que haria
#   ./aws-desplegar.sh --aplicar --publico   crea o reutiliza todo y espera a que responda por HTTPS
#   ./aws-desplegar.sh --estado              URL, estado y si responde
#   ./aws-desplegar.sh --reanudar --publico  prende la EC2 y reabre 80/443
#   ./aws-desplegar.sh --actualizar          git pull + rebuild en la EC2 (por SSM)
#   ./aws-desplegar.sh --detener             apaga la EC2 (no cobra computo; la IP se conserva)
#
# URL estable: Elastic IP + https://<ip-con-guiones>.sslip.io, con certificado
# de Let's Encrypt que emite Caddy. Para emitirlo Let's Encrypt tiene que
# llegar al puerto 80: sin --publico no hay certificado.
# Credenciales del lab en ~/.aws/credentials. Los secretos van al Parameter
# Store como SecureString; no pasan por el user-data ni por el repo.
set -euo pipefail

REGION="${REGION:-us-east-1}"
CUENTA_ESPERADA="${CUENTA_ESPERADA:-416781953421}"   # lab de la tienda; vacio = no verificar
NOMBRE="tienda-ia"
SG_NOMBRE="tienda-ia-sg"
TIPO="t3.medium"
DISCO_GB=30
AQUI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export AWS_PAGER=""

APLICAR=0; PUBLICO=0; ACCION=desplegar
for a in "$@"; do
  case "$a" in
    --aplicar) APLICAR=1 ;;
    --publico) PUBLICO=1 ;;
    --estado) ACCION=estado ;;
    --reanudar) ACCION=reanudar; APLICAR=1 ;;
    --detener) ACCION=detener; APLICAR=1 ;;
    --actualizar) ACCION=actualizar; APLICAR=1 ;;
    *) echo "opcion desconocida: $a" >&2; exit 2 ;;
  esac
done

log(){ printf '\n==> %s\n' "$*"; }
hacer(){ if [ "$APLICAR" = 1 ]; then "$@"; else printf '    [simulado] %s\n' "$*"; fi; }
die(){ printf '\nERROR: %s\n' "$*" >&2; exit 1; }

# sts responde aunque el lab este detenido (voc-cancel-cred): se prueba ademas una llamada real.
CUENTA=$(aws sts get-caller-identity --query Account --output text 2>/dev/null) \
  || die "credenciales vencidas: copiar AWS Details -> AWS CLI a ~/.aws/credentials"
aws ec2 describe-vpcs --region "$REGION" --max-items 1 >/dev/null 2>&1 \
  || die "credenciales canceladas: el lab esta detenido (Start Lab y copiar las credenciales nuevas)"
if [ -n "$CUENTA_ESPERADA" ] && [ "$CUENTA" != "$CUENTA_ESPERADA" ]; then
  die "la cuenta $CUENTA no es la del lab de la tienda ($CUENTA_ESPERADA). Si es un lab nuevo: CUENTA_ESPERADA=$CUENTA $0 $*"
fi

instancia(){
  aws ec2 describe-instances --region "$REGION" \
    --filters Name=tag:Name,Values="$NOMBRE" Name=instance-state-name,Values=pending,running,stopping,stopped \
    --query 'Reservations[0].Instances[0].InstanceId' --output text 2>/dev/null
}
eip(){
  aws ec2 describe-addresses --region "$REGION" --filters Name=tag:Name,Values="$NOMBRE" \
    --query "Addresses[0].$1" --output text 2>/dev/null
}
dominio(){ echo "${1//./-}.sslip.io"; }
responde(){ curl -s -o /dev/null -m 8 -w '%{http_code}' "https://$(dominio "$1")/_stcore/health" 2>/dev/null || true; }

VPC=$(aws ec2 describe-vpcs --region "$REGION" --filters Name=isDefault,Values=true --query 'Vpcs[0].VpcId' --output text)
SG=$(aws ec2 describe-security-groups --region "$REGION" \
      --filters Name=group-name,Values="$SG_NOMBRE" Name=vpc-id,Values="$VPC" \
      --query 'SecurityGroups[0].GroupId' --output text 2>/dev/null || echo None)
ID=$(instancia)

abrir_puertos(){
  local cidr viejas
  if [ "$PUBLICO" = 1 ]; then
    cidr="0.0.0.0/0"
  else
    cidr="$(curl -s https://checkip.amazonaws.com)/32"
    echo "    AVISO: sin --publico Let's Encrypt no llega al puerto 80 y no habra certificado."
  fi
  # Se reemplazan las reglas anteriores: la IP propia cambia.
  viejas=$(aws ec2 describe-security-groups --region "$REGION" --group-ids "$SG" \
            --query 'SecurityGroups[0].IpPermissions' --output json)
  if [ "$viejas" != "[]" ]; then
    hacer aws ec2 revoke-security-group-ingress --region "$REGION" --group-id "$SG" --ip-permissions "$viejas" >/dev/null
  fi
  for puerto in 80 443; do
    hacer aws ec2 authorize-security-group-ingress --region "$REGION" --group-id "$SG" \
      --protocol tcp --port "$puerto" --cidr "$cidr" >/dev/null
  done
  echo "    puertos 80/443 abiertos a $cidr (sin SSH: acceso por SSM)"
}

asociar_eip(){
  local asig
  asig=$(eip AllocationId)
  if [ "$asig" = "None" ] || [ -z "$asig" ]; then
    asig=$(aws ec2 allocate-address --region "$REGION" --domain vpc \
            --tag-specifications "ResourceType=elastic-ip,Tags=[{Key=Name,Value=$NOMBRE}]" \
            --query AllocationId --output text)
    echo "    Elastic IP nueva: $(eip PublicIp)"
  fi
  aws ec2 associate-address --region "$REGION" --instance-id "$1" --allocation-id "$asig" \
    --allow-reassociation >/dev/null
}

esperar(){
  local ip
  aws ec2 wait instance-running --region "$REGION" --instance-ids "$1"
  asociar_eip "$1"
  ip=$(eip PublicIp)
  echo "    URL: https://$(dominio "$ip")  (la primera vez se construye la imagen: 10-15 min)"
  for _ in $(seq 1 120); do
    [ "$(responde "$ip")" = 200 ] && { echo "    responde: https://$(dominio "$ip")"; return 0; }
    sleep 10
  done
  die "no respondio en 20 min. En la EC2 (SSM): journalctl -u tienda-ia; docker compose -f /opt/tienda-ia/docker-compose.yml logs"
}

case "$ACCION" in
  estado)
    [ "$ID" != "None" ] || die "no hay instancia $NOMBRE"
    ESTADO=$(aws ec2 describe-instances --region "$REGION" --instance-ids "$ID" \
              --query 'Reservations[0].Instances[0].State.Name' --output text)
    IP=$(eip PublicIp)
    echo "$ID  $ESTADO  https://$(dominio "$IP")  health=$(responde "$IP")"
    exit 0 ;;
  detener)
    [ "$ID" != "None" ] || die "no hay instancia $NOMBRE"
    aws ec2 stop-instances --region "$REGION" --instance-ids "$ID" >/dev/null
    echo "deteniendo $ID (la Elastic IP y la URL se conservan)"
    exit 0 ;;
  reanudar)
    [ "$ID" != "None" ] || die "no hay instancia $NOMBRE: correr con --aplicar"
    aws ec2 start-instances --region "$REGION" --instance-ids "$ID" >/dev/null
    abrir_puertos
    esperar "$ID"
    exit 0 ;;
  actualizar)
    [ "$ID" != "None" ] || die "no hay instancia $NOMBRE"
    CMD=$(aws ssm send-command --region "$REGION" --instance-ids "$ID" \
          --document-name AWS-RunShellScript \
          --parameters 'commands=["export HOME=/root","git -C /opt/tienda-ia pull --ff-only","systemctl restart tienda-ia"]' \
          --query Command.CommandId --output text)
    echo "    comando SSM $CMD enviado"
    aws ssm wait command-executed --region "$REGION" --command-id "$CMD" --instance-id "$ID" || true
    esperar "$ID"
    exit 0 ;;
esac

[ "$APLICAR" = 1 ] || echo "SIMULACION: no se cambia nada. Agregar --aplicar para ejecutar."

log "Secretos al Parameter Store (/tienda-ia/*)"
[ -f "$AQUI/.env" ] || die "falta .env"
for clave in GROQ_API_KEY DUENO_CLAVE_HASH; do
  valor=$(grep -E "^$clave=" "$AQUI/.env" | head -1 | cut -d= -f2-)
  [ -n "$valor" ] || die "$clave vacio en .env (la clave del dueño se crea con: uv run python acceso.py)"
  hacer aws ssm put-parameter --region "$REGION" --name "/tienda-ia/$clave" --type SecureString \
    --value "$valor" --overwrite >/dev/null
  echo "    /tienda-ia/$clave (${#valor} caracteres, valor no mostrado)"
done

log "Security group $SG_NOMBRE"
if [ "$SG" = "None" ] || [ -z "$SG" ]; then
  if [ "$APLICAR" = 1 ]; then
    SG=$(aws ec2 create-security-group --region "$REGION" --group-name "$SG_NOMBRE" \
          --description "HTTP/HTTPS para Caddy, sin SSH (acceso por SSM)" --vpc-id "$VPC" --query GroupId --output text)
    echo "    creado $SG"
  else
    echo "    [simulado] crear $SG_NOMBRE en $VPC"; SG="sg-simulado"
  fi
else
  echo "    ya existia $SG"
fi
if [ "$SG" != "sg-simulado" ]; then abrir_puertos; fi

log "EC2 $NOMBRE"
if [ "$ID" != "None" ] && [ -n "$ID" ]; then
  echo "    ya existia $ID"
  [ "$APLICAR" = 1 ] && esperar "$ID"
  exit 0
fi
AMI=$(aws ssm get-parameter --region "$REGION" \
       --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64 \
       --query Parameter.Value --output text)
SUBNET=$(aws ec2 describe-subnets --region "$REGION" --filters Name=vpc-id,Values="$VPC" \
          --query 'Subnets[?MapPublicIpOnLaunch==`true`]|[0].SubnetId' --output text)
echo "    $TIPO · AMI $AMI · subred $SUBNET · ${DISCO_GB} GB · Elastic IP"
if [ "$APLICAR" = 1 ]; then
  ID=$(aws ec2 run-instances --region "$REGION" --image-id "$AMI" --instance-type "$TIPO" \
        --subnet-id "$SUBNET" --security-group-ids "$SG" --associate-public-ip-address \
        --iam-instance-profile Name=LabInstanceProfile \
        --metadata-options HttpTokens=required \
        --block-device-mappings "[{\"DeviceName\":\"/dev/xvda\",\"Ebs\":{\"VolumeSize\":$DISCO_GB,\"VolumeType\":\"gp3\",\"DeleteOnTermination\":true}}]" \
        --user-data "file://$AQUI/aws-user-data.sh" \
        --tag-specifications "ResourceType=instance,Tags=[{Key=Name,Value=$NOMBRE}]" \
        --query 'Instances[0].InstanceId' --output text)
  echo "    creada $ID"
  esperar "$ID"
else
  echo "    [simulado] run-instances con aws-user-data.sh + Elastic IP"
fi
