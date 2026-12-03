#!/bin/bash
# Destroys the AWS demo environment and checks nothing tagged with it is left, so nothing
# keeps costing money after the demo. Run from your machine, with the credentials you used
# for `terraform apply`:
#
#   deploy/aws/teardown.sh            asks before destroying
#   deploy/aws/teardown.sh --yes      doesn't ask
#
# Buckets (every version of every object), images and the app secret go with it; the
# database is deleted without a final snapshot. That is the point: it's a demo.
set -euo pipefail

TF_DIR=$(cd "$(dirname "$0")/terraform" && pwd)
tf() { terraform -chdir="$TF_DIR" "$@"; }

if [[ ! -f $TF_DIR/terraform.tfstate ]] && ! tf state list >/dev/null 2>&1; then
  echo "No Terraform state in $TF_DIR: nothing to destroy from here." >&2
  exit 1
fi

region=$(tf output -json github_variables | jq -r .AWS_REGION)
name=$(tf output -raw name)
account=$(aws sts get-caller-identity --query Account --output text)

echo "About to destroy OpsPilot ($name) in account $account, region $region:"
tf state list | sed 's/^/  /'
if [[ ${1:-} != --yes ]]; then
  read -r -p "Type the project name ($name) to destroy it: " answer
  [[ $answer == "$name" ]] || { echo "Not destroyed."; exit 1; }
fi

tf destroy -auto-approve

# What's still tagged Project=<name>? Tag listings can lag deletion by a few minutes, so
# check a few times before calling anything a leftover
echo "Checking for leftovers..."
for attempt in 1 2 3 4 5 6; do
  left=$(aws resourcegroupstaggingapi get-resources --region "$region" \
    --tag-filters "Key=Project,Values=$name" \
    --query 'ResourceTagMappingList[].ResourceARN' --output text)
  [[ -z $left ]] && break
  [[ $attempt == 6 ]] && break
  sleep 30
done
if [[ -n $left ]]; then
  echo "Still tagged Project=$name (may be deleting; check again, then remove by hand):"
  tr '\t' '\n' <<<"$left" | sed 's/^/  /'
  exit 1
fi
echo "Nothing left. OpsPilot is gone from $region."
