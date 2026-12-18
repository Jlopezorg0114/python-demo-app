#!/usr/bin/env bash
# -----------------------------------------------------------------------------
# One-time setup: GitHub environments "dev" and "prod" for this repository,
# so its pipelines can sign in to Azure with OIDC (no stored password).
#
# Creates NOTHING in Azure. It only READS the client ID of each environment's
# managed identity (id-lopez-<env>-eus2-github-app), which terraform-azure-live
# creates through its pipeline, and stores the IDs as environment secrets:
#   AZURE_CLIENT_ID, AZURE_TENANT_ID, AZURE_SUBSCRIPTION_ID
# (IDs, not passwords; kept as secrets because this repository is public.)
#
#   dev:  main branch only, no approval
#   prod: main branch only, approval by PROD_REVIEWER
#
# An environment whose identity doesn't exist yet is skipped; run this again
# after applying it. Safe to re-run.
#
# Needs: az (signed in to the lopez-test subscription), gh (signed in).
# Run:   ./bootstrap/github-environments.sh
# -----------------------------------------------------------------------------
set -euo pipefail

GITHUB_REPO="Jlopezorg0114/python-demo-app"
EXPECTED_SUBSCRIPTION="lopez-test"
PROD_REVIEWER="Jlopez0114"
ENVIRONMENTS=(dev prod)

step() { printf '\n==> %s\n' "$1"; }

step "Checking Azure subscription and GitHub access"
current=$(az account show --query name -o tsv)
if [[ "$current" != "$EXPECTED_SUBSCRIPTION" ]]; then
  echo "ERROR: az is on '$current'. Run: az account set --subscription $EXPECTED_SUBSCRIPTION" >&2
  exit 1
fi
SUBSCRIPTION_ID=$(az account show --query id -o tsv)
TENANT_ID=$(az account show --query tenantId -o tsv)
gh api "repos/$GITHUB_REPO" --jq .full_name >/dev/null
REVIEWER_ID=$(gh api "users/$PROD_REVIEWER" --jq .id)
echo "OK: Azure '$current', GitHub repo $GITHUB_REPO, prod reviewer $PROD_REVIEWER."

cat <<EOF

This will create or update (GitHub only, nothing in Azure):
  environments dev (main only) and prod (main only + approval by $PROD_REVIEWER),
  each with secrets AZURE_CLIENT_ID, AZURE_TENANT_ID, AZURE_SUBSCRIPTION_ID.
Cost: free.
EOF
read -r -p "Type 'yes' to continue: " answer
[[ "$answer" == "yes" ]] || { echo "Cancelled."; exit 1; }

for env in "${ENVIRONMENTS[@]}"; do
  step "[$env] Environment and secrets"
  identity="id-lopez-$env-eus2-github-app"
  client_id=$(az identity show -g "rg-lopez-$env-eus2" -n "$identity" --query clientId -o tsv 2>/dev/null || true)
  if [[ -z "$client_id" ]]; then
    echo "   - skipped: identity $identity doesn't exist yet (apply $env in terraform-azure-live first)"
    continue
  fi

  # Both environments: only the main branch may deploy.
  if [[ "$env" == "prod" ]]; then
    printf '{"reviewers":[{"type":"User","id":%s}],"prevent_self_review":false,"deployment_branch_policy":{"protected_branches":false,"custom_branch_policies":true}}' "$REVIEWER_ID" \
      | gh api -X PUT "repos/$GITHUB_REPO/environments/$env" --silent --input -
  else
    echo '{"deployment_branch_policy":{"protected_branches":false,"custom_branch_policies":true}}' \
      | gh api -X PUT "repos/$GITHUB_REPO/environments/$env" --silent --input -
  fi
  if ! gh api "repos/$GITHUB_REPO/environments/$env/deployment-branch-policies" --jq '.branch_policies[].name' | grep -qx main; then
    gh api -X POST "repos/$GITHUB_REPO/environments/$env/deployment-branch-policies" -f name=main -f type=branch --silent
  fi
  if [[ "$env" == "prod" ]]; then
    echo "   = prod: main branch only, approval by $PROD_REVIEWER"
  else
    echo "   = dev: main branch only, no approval"
  fi

  # --body passes the value directly; nothing is written to disk or printed.
  gh secret set AZURE_CLIENT_ID --env "$env" --repo "$GITHUB_REPO" --body "$client_id"
  gh secret set AZURE_TENANT_ID --env "$env" --repo "$GITHUB_REPO" --body "$TENANT_ID"
  gh secret set AZURE_SUBSCRIPTION_ID --env "$env" --repo "$GITHUB_REPO" --body "$SUBSCRIPTION_ID"
done

step "Done"
echo "Check: GitHub repo > Settings > Environments."
