# python-demo-app

A small FastAPI app (`app/`), its tests (`tests/`), a Dockerfile (Python 3.13, arm64 images for the Arm64 AKS nodes) and Kubernetes files (`k8s/dev`, `k8s/prod`). Deployed to AKS by its own pipelines, which call `github-reusable-workflows`.

## Local commands

```
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -v
ruff check . && ruff format --check .
```

Settings come from environment variables (`app/config.py`); see `.env.example`. Never commit a real `.env`.

## Pipelines (GitHub Actions)

| Workflow | When | What |
|---|---|---|
| `ci.yml` | every PR | tests, lint, image build and scan |
| `cd.yml` | push to `main` (or by hand) | build arm64, scan, push to the dev registry **by digest**, deploy to dev AKS, check `/health` and `/version` |
| `promote.yml` | by hand, with a full commit SHA | copy the **same digest** to the prod registry (no rebuild) and deploy to prod after approval |

## Things that look odd but are deliberate

- The manifests in `k8s/` hold a **placeholder image**; CD sets the real image by digest at deploy time. That's why ArgoCD shows this app as OutOfSync: never Sync it there.
- The app deploys into the `default` namespace: the app pipeline only has AKS RBAC Writer there.
- `APP_API_KEY` comes from the GitHub environment secret, copied into the Kubernetes Secret `python-demo-app-secrets` at deploy time. It is never in Git. `GET /admin/config` checks it with `secrets.compare_digest`.
- The pod runs as ServiceAccount `python-demo-app`, with no roles and no token mounted.
- `bootstrap/github-environments.sh` creates the app's GitHub environments; the student runs it.

## Project rules (all four repos)

This is a beginner DevOps learning project built from a teacher's brief. Explain plainly and step by step before doing anything.

- **Azure resources are created only by GitHub Actions.** Never locally, never by a script. Only exceptions: the Terraform state storage (`rg-tfstate`) and the bootstrap scripts, which the student runs.
- **Never run a local `apply` or `destroy`.** Read-only commands (`az ... show/list`, `kubectl get/describe/logs`, `validate`, `test`, plans) are fine.
- **Plan before every apply**, and read the plan with the student.
- **Ask before installing anything.**
- **The student merges PRs, pushes tags, creates releases and runs pipelines and bootstrap scripts.** Claude prepares branches and PRs and gives the exact commands.
- **This repo is public:** no secrets, and no private IDs (email, subscription, tenant or object IDs) in code, docs or outputs. Object IDs go in GitHub environment variables.
- Pin everything: module and workflow versions, actions by commit SHA, tools, chart versions. "Latest" is never used.
- Subscription **lopez-test**, region **eastus2**.
- Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; PR bodies end with `🤖 Generated with [Claude Code](https://claude.com/claude-code)`.
- Don't run commands or deploy configurations you don't understand (teacher, Section 13).

The other repos: `terraform-azure-modules` (modules), `terraform-azure-live` (environments), `github-reusable-workflows` (shared CI/CD), `python-demo-app` (the app). They live side by side in `~/azure-platform`.
