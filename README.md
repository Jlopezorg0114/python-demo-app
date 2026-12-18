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
```

## Settings (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `APP_ENV` | `local` (`production` in the image) | Where it runs |
| `APP_GREETING` | `Hello from python-demo-app` | Homepage text |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` |
| `PORT` | `8000` | Port to listen on |
| `GIT_COMMIT` | `unknown` | Set at image build time; shown by `/version` |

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

`k8s/dev/` and `k8s/prod/` hold the same four objects; prod runs 2 copies.

| File | Object | Purpose |
|---|---|---|
| `00-namespace.yaml` | Namespace `demo-app` | Keeps the app's objects together |
| `10-configmap.yaml` | ConfigMap | The environment variables |
| `20-deployment.yaml` | Deployment | Runs the pods: probes on `/health`, CPU/memory limits, non-root, read-only filesystem |
| `30-service.yaml` | Service (LoadBalancer) | Public IP, port 80 -> pods on 8000 |

The image is not in the files: the pipeline builds, scans and pushes it to
the environment's Azure Container Registry, then sets it on the Deployment
by digest. AKS pulls it with its kubelet identity (AcrPull role), so there
are no registry passwords anywhere.

## CI

`.github/workflows/ci.yml` runs on every pull request: the unit tests, then
an image build + Trivy vulnerability scan (HIGH/CRITICAL with a fix available
fail the check). Both use the shared workflows in `github-reusable-workflows`.
