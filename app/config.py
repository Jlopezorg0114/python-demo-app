"""Settings, read from ENVIRONMENT VARIABLES (never hard-coded).

Why environment variables: the SAME container image runs everywhere (your
laptop, dev, prod); only the environment changes. Kubernetes sets them from
a ConfigMap (k8s/10-configmap.yaml); locally you set them in the shell or
copy .env.example.

| Variable     | Default                   | Meaning                               |
|--------------|---------------------------|---------------------------------------|
| APP_ENV      | local                     | Where it runs: local, dev, prod       |
| APP_GREETING | Hello from python-demo-app | Text returned by the homepage         |
| LOG_LEVEL    | INFO                      | DEBUG, INFO, WARNING, ERROR, CRITICAL |
| PORT         | 8000                      | Port the server listens on            |
| GIT_COMMIT   | unknown                   | Commit the image was built from (set at build time) |
| APP_API_KEY  | (empty)                   | SECRET: key for GET /admin/config   |

APP_API_KEY is a secret: on AKS it comes from the Kubernetes Secret
python-demo-app-secrets, which the pipeline creates from a GitHub
environment secret at deploy time. It is never in Git, never logged, and
hidden from repr() so it can't leak into an error message.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


@dataclass(frozen=True)
class Settings:
    app_env: str = "local"
    greeting: str = "Hello from python-demo-app"
    log_level: str = "INFO"
    port: int = 8000
    git_commit: str = "unknown"
    api_key: str = field(default="", repr=False)  # secret: never printed

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> Settings:
        """Build settings from environment variables, checking each one.

        A bad value stops the app at start-up with a clear message, instead
        of failing later in a confusing way.
        """
        env = os.environ if env is None else env

        log_level = env.get("LOG_LEVEL", cls.log_level).upper()
        if log_level not in LOG_LEVELS:
            allowed = ", ".join(LOG_LEVELS)
            raise ValueError(f"LOG_LEVEL must be one of {allowed} (got {log_level!r}).")

        port_text = env.get("PORT", str(cls.port))
        if not port_text.isdigit() or not 1 <= int(port_text) <= 65535:
            raise ValueError(f"PORT must be a number from 1 to 65535 (got {port_text!r}).")

        return cls(
            app_env=env.get("APP_ENV", cls.app_env),
            greeting=env.get("APP_GREETING", cls.greeting),
            log_level=log_level,
            port=int(port_text),
            git_commit=env.get("GIT_COMMIT", cls.git_commit),
            api_key=env.get("APP_API_KEY", ""),
        )
