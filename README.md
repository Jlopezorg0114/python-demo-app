# python-demo-app

A small Python web service (FastAPI), packaged with Docker and deployed to
Azure Kubernetes Service (AKS) by GitHub Actions. It is deliberately simple:
the point is the **software delivery lifecycle**, from code to a running
container on Kubernetes.

## Endpoints

| Path | Returns | Used by |
|---|---|---|
| `GET /` | `{"message": "...", "environment": "dev"}` | people |
| `GET /health` | `{"status": "ok"}` | Docker `HEALTHCHECK`, Kubernetes probes |
| `GET /version` | `{"version": "0.1.0", "commit": "abc1234"}` | checking which code is running |
| `GET /admin/config` | non-secret settings; needs header `X-API-Key` (401 without it) | showing that the Secret reached the app |
| `GET /docs` | interactive API documentation (generated) | people |

## Layout

```
app/
  __init__.py         app version (__version__)
  __main__.py         "python -m app": starts the Uvicorn server on $PORT
  config.py           settings from environment variables, checked at start-up
  logging_config.py   JSON logs to stdout
  main.py             the FastAPI app: endpoints + request logging
tests/test_app.py     unit tests (pytest)
requirements.txt      runtime dependencies, exact versions
requirements-dev.txt  + test tools
Dockerfile            two-stage image, non-root user, health check
.dockerignore         what never goes into the image
.env.example          example settings for local runs
k8s/dev/, k8s/prod/   Kubernetes manifests per environment
pyproject.toml        pytest + Ruff settings
.github/workflows/    ci.yml, cd.yml, promote.yml
bootstrap/            one-time GitHub environment setup
```

## Settings (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `APP_ENV` | `local` (`production` in the image) | Where it runs |
| `APP_GREETING` | `Hello from python-demo-app` | Homepage text |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` |
| `PORT` | `8000` | Port to listen on |
| `GIT_COMMIT` | `unknown` | Set at image build time; shown by `/version` |
| `APP_API_KEY` | empty | **Secret.** Key for `/admin/config`. On AKS it comes from a Kubernetes Secret; never in Git, never logged |

A bad value (e.g. `LOG_LEVEL=LOUD`, `PORT=abc`) stops the app at start-up
with a clear error. The same image runs everywhere; only these change.

## Logging

One JSON object per line on standard output, for example:

```json
{"time": "2026-12-17T10:00:00.123Z", "level": "INFO", "logger": "app.requests", "message": "GET / 200", "method": "GET", "path": "/", "status": 200, "duration_ms": 1.4, "client": "127.0.0.1"}
```

Every request is logged with its status and duration. Health checks are
logged at `DEBUG` only, so probes don't flood the logs.

## 1. Run locally (Python)

```bash
python3 -m venv .venv                      # a private Python for this project
source .venv/bin/activate                  # use it in this terminal
pip install -r requirements-dev.txt        # app + test tools

python -m pytest -v                        # unit tests
python -m app                              # start: http://localhost:8000
```

In another terminal:

```bash
curl -s localhost:8000/ ; echo
curl -s localhost:8000/health ; echo
curl -s localhost:8000/version ; echo
APP_ENV=laptop APP_GREETING="Hi" PORT=9000 python -m app   # settings from env vars
```

Stop the server with Ctrl+C; leave the virtual environment with `deactivate`.

## 2. Build and test the container (Docker)

Docker Desktop must be running.

```bash
docker build -t python-demo-app:local --build-arg GIT_COMMIT=$(git rev-parse --short HEAD) .
docker run -d --name demo -p 8000:8000 -e APP_ENV=docker python-demo-app:local

curl -s localhost:8000/ ; echo             # {"message": ..., "environment": "docker"}
curl -s localhost:8000/version ; echo      # shows the commit baked in at build time
docker ps --filter name=demo               # STATUS shows "(healthy)" after ~10 s
docker logs demo                           # the JSON log lines
docker exec demo id                        # uid=10001(app): not root

docker rm -f demo                          # stop and remove
```

What the image does: stage 1 installs the packages into a virtual
environment; stage 2 copies only that and `app/` into a clean
`python:3.13-slim`, runs as user 10001, and checks `/health` itself.

## 3. Kubernetes

`k8s/dev/` and `k8s/prod/` hold the same objects; prod runs 2 copies.
They go in the namespace **`default`**: the pipeline's identity may write
only there (creating a namespace needs cluster-admin rights, which the
pipeline deliberately doesn't have).

| File | Object | Purpose |
|---|---|---|
| `05-serviceaccount.yaml` | ServiceAccount | The app's own identity in Kubernetes: no roles, token not mounted |
| `10-configmap.yaml` | ConfigMap | The environment variables (not secret) |
| *(created by the pipeline)* | Secret `python-demo-app-secrets` | `APP_API_KEY`, copied from the GitHub environment secret at deploy time |
| `20-deployment.yaml` | Deployment | Runs the pods: probes on `/health`, CPU/memory limits, non-root, read-only filesystem |
| `30-service.yaml` | Service (LoadBalancer) | Public IP, port 80 -> pods on 8000 |

**Where the pods run.** The cluster has two node pools, both **Arm64**
(`Standard_D2pls_v7`), Regular (not Spot):

- `system` is tainted `CriticalAddonsOnly`, so it runs Kubernetes' own pods only.
- `apppool` has no taint and runs the app.

The Deployment has `nodeSelector: kubernetes.io/arch: arm64`, because the
image is built for `linux/arm64`.

**The Secret is not in the files either.** Each GitHub environment (`dev`,
`prod`) holds an encrypted secret `APP_API_KEY`. At deploy time the shared
`k8s-deploy` workflow copies it into the Kubernetes Secret
`python-demo-app-secrets`, and the Deployment reads it as an environment
variable. To set or change it (a different value per environment):

```
KEY=$(openssl rand -hex 32)
printf '%s' "$KEY" | gh secret set APP_API_KEY --env dev
security add-generic-password -U -a "$USER" -s python-demo-app-dev-api-key -w "$KEY"
```

The last line keeps a copy in your macOS Keychain, because GitHub never
shows a secret again. Check it works (expect 200 with the key, 401 without):

```
curl -H "X-API-Key: $(security find-generic-password -s python-demo-app-dev-api-key -w)" http://<EXTERNAL-IP>/admin/config
```

The image is not in the files: the pipeline builds, scans and pushes it to
the environment's Azure Container Registry, then sets it on the Deployment
by digest. AKS pulls it with its kubelet identity (AcrPull role), so there
are no registry passwords anywhere.

## CI/CD

| Workflow | When | What |
|---|---|---|
| `ci.yml` (**CI**) | every pull request | tests, Ruff lint + format check, image build + Trivy scan. Nothing signs in to Azure |
| `cd.yml` (**CD**) | every merge to `main` (or by hand) | the same checks, then publish to the dev registry and deploy to dev AKS with a health check |
| `promote.yml` (**Promote to prod**) | by hand | copy a tested dev image to the prod registry by digest, optionally deploy it to prod |

All jobs use the shared, versioned workflows in `github-reusable-workflows`.

### CD, step by step

```
test + lint ─> build & scan ─> publish to dev ACR ─> deploy to dev AKS ─> health check
               tag = commit     pinned by digest      (only if the        /health 200,
                                                      cluster exists)     /version = commit
```

1. **Tests** (pytest) and **code quality** (Ruff) on the merged code.
2. **Build once** for **linux/arm64** on GitHub's native Arm runner, stamped with the commit (`GIT_COMMIT`), tagged with the
   full commit SHA, scanned with Trivy. Only a passing image goes on.
3. **Sign in to Azure with OIDC** as `id-lopez-dev-eus2-github-app` (GitHub
   environment `dev`; no stored password) and **push** to `acrlopezdeveus2`.
   The result is the image's **digest** (`sha256:...`).
4. **Deploy** (when the dev cluster exists): apply `k8s/dev`, set the image
   **by digest**, wait for the rollout, then call the app from outside:
   `/health` must answer 200 and `/version` must report this commit.
   No cluster (the normal state, to save money) → the deploy is skipped and
   the run still passes; run CD again by hand once the cluster exists.

### Immutable image versions (why not `latest`)

- A **tag** is a movable label: `latest` today and `latest` tomorrow can be
  different images, so you can't tell what is running or roll back to it.
- Here every image is tagged with the **commit SHA** it was built from, so
  each tag names one build of one commit, and `/version` reports it.
- Deployments use the **digest**, the fingerprint of the image's exact bytes.
  Even if someone re-pushed a tag, a digest can't change.

### Promoting dev → prod without rebuilding

Run **Actions → Promote to prod → Run workflow** with the full commit SHA
(from the CD run) and, during an AKS window, tick **deploy**.

1. **Find the dev image** for that commit and read its digest.
2. **Promote** (environment `prod`: main only, needs approval): copy the
   image registry-to-registry to `acrlopezprodeus2`. The workflow checks the
   copy has the **same digest**: prod gets exactly the bytes tested in dev.
   Rebuilding could pick up newer packages and ship an untested image.
3. **Deploy (prod)** (optional, needs approval): same deploy + health check
   as dev, with `k8s/prod`.

Needs the prod infrastructure applied in `terraform-azure-live` first.

## Troubleshooting

Start with `kubectl get pods -o wide`, then `kubectl describe pod -l app.kubernetes.io/name=python-demo-app` (read **Events** at the bottom) and `kubectl logs deploy/python-demo-app`.

| Symptom | Cause | Fix |
|---|---|---|
| A pod with image `python-demo-app:placeholder` in `ImagePullBackOff` | The manifests are applied before the pipeline sets the real image (first deploy, or a changed Deployment) | Nothing: the pipeline sets the image by digest a moment later and the rollout replaces it |
| `CreateContainerConfigError`: secret "python-demo-app-secrets" not found | The Secret is missing (deployed without the pipeline) | Deploy through CD / Promote; make sure the environment has `APP_API_KEY` |
| `/admin/config` answers **503** | No `APP_API_KEY` in the pod | Same as above, then restart: `kubectl rollout restart deploy/python-demo-app` (needs write access) |
| `/admin/config` answers **401** | Missing or wrong key, or the other environment's key | Use the key for that environment: `security find-generic-password -s python-demo-app-<env>-api-key -w` |
| Pod **Pending**: "didn't match Pod's node affinity/selector" or "untolerated taint" | Only the Arm64 `apppool` may run the app; the system pool is tainted | Check `az aks nodepool list ...`: `apppool` must exist with nodes |
| One startup-probe "connection refused" right after start | The app needs a second to open its port | Normal; the startup probe allows 30 s |
| `kubectl get nodes` / `get secret`: **Forbidden** | AKS RBAC Reader covers namespaced objects only and never Secrets | By design (least privilege). Nodes: `az aks nodepool list -g <rg> --cluster-name <cluster> -o table` |
| CD says "No dev cluster ... deploy skipped" | AKS isn't running | Expected outside AKS windows; run CD again once the cluster exists |
| Promote fails: "Enter the full 40-character commit SHA" | A short SHA was entered | `git rev-parse HEAD` on `main`, or copy it from the CD run |
| Trivy fails the build with HIGH findings | Outdated OS packages or libraries in the image | The Dockerfile upgrades OS packages and removes pip; rebuild picks up fixes |

### Azure access (one-time setup)

The identities, their trust (federated credentials) and their roles are
created by `terraform-azure-live`'s pipeline:

| Identity | Roles |
|---|---|
| `id-lopez-dev-eus2-github-app` | AcrPush on the dev registry; with AKS: Cluster User + RBAC Writer on namespace `default` |
| `id-lopez-prod-eus2-github-app` | the same in prod, plus AcrPull on the dev registry (to promote) |

Each trusts only this repository's jobs in the GitHub environment of the
same name. To create those environments and their secrets, run once (and
again after prod is applied):

```bash
./bootstrap/github-environments.sh
```

It creates nothing in Azure; it reads each identity's client ID and stores
it with the tenant and subscription IDs as environment secrets.
