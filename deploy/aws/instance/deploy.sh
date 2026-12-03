#!/bin/bash
# Deploys one release on the OpsPilot machine. The GitHub workflow uploads the repository's
# deploy/ directory as a bundle, then runs this through SSM Run Command:
#
#   deploy.sh <image tag>        deploy that release (the tag is the git commit)
#   deploy.sh --ecr-login-only   only refresh the image pull secret (the 6-hourly timer)
#
# It reads where everything is from the SSM parameter Terraform wrote, builds the Kubernetes
# Secret from Secrets Manager (generating the application's own secrets on the first run),
# applies the AWS overlay with this release's images, runs the migration, waits for the
# rollout and smoke-tests the result. Any step failing fails the deploy, and the workflow
# with it; the previous pods keep serving until new ones are ready.
set -euo pipefail

export KUBECONFIG=/etc/rancher/k3s/k3s.yaml
# k3s puts kubectl in /usr/local/bin. Added at the end, so a tool earlier on PATH wins
export PATH=$PATH:/usr/local/bin
NAME=${OPSPILOT_NAME:-opspilot}
HOME_DIR=${OPSPILOT_HOME:-/opt/opspilot}
RUN_DIR=${OPSPILOT_RUN_DIR:-/run} # memory-backed: secrets never touch the disk
NS=opspilot
HERE=$(cd "$(dirname "$0")" && pwd)
BUNDLE=$(cd "$HERE/../../.." && pwd) # the release: deploy/ and nothing else

imds() {
  local token
  token=$(curl -sf -X PUT http://169.254.169.254/latest/api/token \
    -H "X-aws-ec2-metadata-token-ttl-seconds: 60")
  curl -sf -H "X-aws-ec2-metadata-token: $token" "http://169.254.169.254/latest/meta-data/$1"
}
AWS_REGION=$(imds placement/region)
export AWS_REGION AWS_DEFAULT_REGION=$AWS_REGION

CONFIG=$(aws ssm get-parameter --name "/$NAME/config" --query Parameter.Value --output text)
cfg() { jq -r --arg k "$1" '.[$k]' <<<"$CONFIG"; }

step() { echo "== $*"; }

# Files with secrets in them are created readable by root only
umask 077

# The registry login as a Kubernetes pull secret. Built in a file, so the token never
# appears on a command line
ecr_login() {
  local dir
  dir=$(mktemp -d "$RUN_DIR/opspilot-ecr.XXXXXX")
  aws ecr get-login-password | python3.11 -c '
import base64, json, sys
registry, path = sys.argv[1], sys.argv[2]
auth = base64.b64encode(("AWS:" + sys.stdin.read().strip()).encode()).decode()
json.dump({"auths": {registry: {"auth": auth}}}, open(path, "w"))
' "$(cfg registry)" "$dir/config.json"
  kubectl get namespace "$NS" >/dev/null 2>&1 || kubectl create namespace "$NS" >/dev/null
  kubectl -n "$NS" create secret generic ecr-pull --type=kubernetes.io/dockerconfigjson \
    --from-file=.dockerconfigjson="$dir/config.json" --dry-run=client -o yaml |
    kubectl apply -f - >/dev/null
  rm -rf "$dir"
}

if [[ ${1:-} == --ecr-login-only ]]; then
  ecr_login
  exit 0
fi
TAG=${1:?usage: deploy.sh <image tag> | --ecr-login-only}
[[ $TAG =~ ^[A-Za-z0-9._-]{1,128}$ ]] || { echo "Not an image tag: $TAG" >&2; exit 2; }

step "Image pull secret"
ecr_login

step "Secrets"
# Kept in files under /run and removed on exit
WORK=$(mktemp -d "$RUN_DIR/opspilot-deploy.XXXXXX")
trap 'rm -rf "$WORK"; [[ -n ${PF_PID:-} ]] && kill "$PF_PID" 2>/dev/null || true' EXIT

app_arn=$(cfg app_secret_arn)
aws secretsmanager get-secret-value --secret-id "$app_arn" --query SecretString \
  --output text >"$WORK/app.json" 2>/dev/null || echo '{}' >"$WORK/app.json"
# Fills in any application secret that isn't there yet (all of them on the first deploy);
# keeps the ones that are, including a GEMINI_API_KEY added with set-secret.sh
python3.11 - "$WORK/app.json" "$WORK/app.new.json" <<'PY'
import base64, json, os, secrets, sys
current = json.load(open(sys.argv[1]))
wanted = {
    "ADMIN_TOKEN": lambda: secrets.token_urlsafe(32),
    "METRICS_TOKEN": lambda: secrets.token_urlsafe(32),
    # A Fernet key: 32 random bytes, URL-safe base64
    "INTEGRATIONS_KEY": lambda: base64.urlsafe_b64encode(os.urandom(32)).decode(),
    "GEMINI_API_KEY": lambda: "",
}
merged = {**{k: make() for k, make in wanted.items() if k not in current}, **current}
json.dump(merged, open(sys.argv[2], "w"))
print("generated: " + (", ".join(k for k in wanted if k not in current) or "nothing"))
PY
if ! cmp -s <(jq -S . "$WORK/app.json") <(jq -S . "$WORK/app.new.json"); then
  aws secretsmanager put-secret-value --secret-id "$app_arn" \
    --secret-string "file://$WORK/app.new.json" >/dev/null
fi

aws secretsmanager get-secret-value --secret-id "$(cfg db_secret_arn)" --query SecretString \
  --output text >"$WORK/db.json"
# The database URL, with the RDS-managed password escaped for a URL; TLS required
python3.11 - "$WORK/db.json" "$WORK/app.new.json" "$WORK/secrets.env" \
  "$(cfg db_host)" "$(cfg db_port)" "$(cfg db_name)" <<'PY'
import json, sys
from urllib.parse import quote
db = json.load(open(sys.argv[1]))
app = json.load(open(sys.argv[2]))
host, port, name = sys.argv[4:7]
url = "postgresql+asyncpg://{}:{}@{}:{}/{}?ssl=require".format(
    quote(db["username"], safe=""), quote(db["password"], safe=""), host, port, name
)
env = {
    "DATABASE_URL": url,
    "REDIS_URL": "redis://redis:6379/0",
    "CELERY_BROKER_URL": "redis://redis:6379/1",
    **{k: app[k] for k in ("ADMIN_TOKEN", "METRICS_TOKEN", "INTEGRATIONS_KEY", "GEMINI_API_KEY")},
}
with open(sys.argv[3], "w") as f:
    for k, v in env.items():
        if "\n" in v:
            raise SystemExit(f"{k} has a newline in it")
        f.write(f"{k}={v}\n")
PY
kubectl -n "$NS" create secret generic opspilot-secrets --from-env-file="$WORK/secrets.env" \
  --dry-run=client -o yaml | kubectl apply -f - >/dev/null
# Pods read the Secret at start: a changed one must restart them (see the annotation below)
SECRETS_HASH=$(sha256sum "$WORK/secrets.env" | cut -c1-16)
if [[ -n $(jq -r '.GEMINI_API_KEY // ""' "$WORK/app.new.json") ]]; then
  EMBEDDINGS=gemini LLM=gemini
else
  # No model key: local embeddings and no agent. Free, and nothing calls a paid API
  EMBEDDINGS=hashing LLM=none
fi
echo "providers: embeddings=$EMBEDDINGS, model=$LLM"

step "Manifests for $TAG"
# Beside the overlay, not inside it (kustomize refuses a layer within the directory it builds on)
RELEASE="$BUNDLE/deploy/k8s/release-aws"
mkdir -p "$RELEASE"
cat >"$RELEASE/kustomization.yaml" <<YAML
# Generated by deploy.sh for this release; not in git
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - ../overlays/aws
images:
  - name: ghcr.io/pranav162074/opspilot-api
    newName: $(cfg api_repository)
    newTag: "$TAG"
  - name: ghcr.io/pranav162074/opspilot-web
    newName: $(cfg web_repository)
    newTag: "$TAG"
commonAnnotations:
  opspilot.io/release: "$TAG"
  opspilot.io/secrets: "$SECRETS_HASH"
patches:
  - target: { kind: ConfigMap, name: opspilot-config }
    patch: |-
      - { op: replace, path: /data/EMBEDDING_PROVIDER, value: $EMBEDDINGS }
      - { op: replace, path: /data/LLM_PROVIDER, value: $LLM }
      - { op: replace, path: /data/TRACING_SAMPLE_RATIO, value: "0" }
      - { op: add, path: /data/STORAGE_BACKEND, value: s3 }
      - { op: add, path: /data/S3_BUCKET, value: $(cfg documents_bucket) }
      - { op: add, path: /data/S3_REGION, value: $AWS_REGION }
YAML
kubectl kustomize "$RELEASE" >"$WORK/manifests.yaml"

step "Apply"
# Traefik runs in kube-system: the API's network policy admits namespaces with this label
kubectl label namespace kube-system opspilot.io/ingress=true --overwrite >/dev/null
# A Job can't be changed, only replaced: each release migrates with a new one
kubectl -n "$NS" delete job opspilot-migrate --ignore-not-found --wait=true
kubectl apply -f "$WORK/manifests.yaml"

step "Migrate"
if ! kubectl -n "$NS" wait --for=condition=complete job/opspilot-migrate --timeout=300s; then
  echo "The migration didn't complete:"
  kubectl -n "$NS" describe job/opspilot-migrate | tail -20 || true
  kubectl -n "$NS" logs job/opspilot-migrate --tail=80 || true
  exit 1
fi

step "Roll out"
for d in redis opspilot-api opspilot-worker opspilot-beat opspilot-web; do
  if ! kubectl -n "$NS" rollout status "deployment/$d" --timeout=300s; then
    kubectl -n "$NS" get pods -o wide || true
    kubectl -n "$NS" describe pods -l "app.kubernetes.io/name=$d" | tail -40 || true
    kubectl -n "$NS" logs "deployment/$d" --tail=60 || true
    exit 1
  fi
done

step "Smoke test"
kubectl -n "$NS" port-forward svc/opspilot-api 18000:8000 >/dev/null 2>&1 &
PF_PID=$!
sleep 3
ADMIN_TOKEN=$(jq -r .ADMIN_TOKEN "$WORK/app.new.json")
METRICS_TOKEN=$(jq -r .METRICS_TOKEN "$WORK/app.new.json")
# The dashboard through the ingress on the machine's own address, as people reach it
python3.11 "$BUNDLE/deploy/smoke.py" --api http://127.0.0.1:18000 \
  --admin-token "$ADMIN_TOKEN" --metrics-token "$METRICS_TOKEN" --web "http://$(imds local-ipv4)"

ln -sfn "$BUNDLE" "$HOME_DIR/current"
step "Deployed $TAG"
