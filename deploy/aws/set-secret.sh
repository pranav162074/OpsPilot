#!/bin/bash
# Sets one of OpsPilot's application secrets in AWS (after the first deploy created them),
# reading the value from the terminal so it's never in your shell history or on a command
# line. The next deploy picks it up and restarts the pods with it.
#
#   deploy/aws/set-secret.sh GEMINI_API_KEY      turns on Gemini embeddings and the agent
#
# Changing the embedding provider changes how documents are indexed: re-index after (README).
set -euo pipefail

key=${1:?usage: set-secret.sh NAME   (GEMINI_API_KEY, ADMIN_TOKEN, METRICS_TOKEN or INTEGRATIONS_KEY)}
case $key in
  GEMINI_API_KEY | ADMIN_TOKEN | METRICS_TOKEN | INTEGRATIONS_KEY) ;;
  *) echo "Unknown secret: $key" >&2; exit 2 ;;
esac

TF_DIR=$(cd "$(dirname "$0")/terraform" && pwd)
secret=$(terraform -chdir="$TF_DIR" output -raw app_secret)
region=$(terraform -chdir="$TF_DIR" output -json github_variables | jq -r .AWS_REGION)

read -r -s -p "$key: " value
echo
[[ -n $value ]] || { echo "Empty; nothing changed." >&2; exit 1; }

umask 077
tmp=$(mktemp)
trap 'rm -f "$tmp" "$tmp.cur"' EXIT
aws secretsmanager get-secret-value --region "$region" --secret-id "$secret" \
  --query SecretString --output text >"$tmp.cur" 2>/dev/null || echo '{}' >"$tmp.cur"
jq --arg k "$key" --rawfile v /dev/stdin '.[$k] = ($v | rtrimstr("\n"))' "$tmp.cur" \
  <<<"$value" >"$tmp"
rm -f "$tmp.cur"
aws secretsmanager put-secret-value --region "$region" --secret-id "$secret" \
  --secret-string "file://$tmp" >/dev/null
echo "$key set. Deploy again (Actions → Deploy to AWS → Run workflow) to use it."
