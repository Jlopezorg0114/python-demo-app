"""Start the web server:  python -m app

Reads PORT (and the other settings) from environment variables and runs
Uvicorn, the server that runs FastAPI apps. Listens on 0.0.0.0 (all network
interfaces), which a container needs so traffic from outside it can arrive.
"""

import uvicorn

from app.config import Settings

if __name__ == "__main__":
    settings = Settings.from_env()
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",  # noqa: S104 - required inside a container
        port=settings.port,
        log_config=None,  # keep our JSON logging (app/logging_config.py)
        access_log=False,  # requests are logged by our middleware
        proxy_headers=True,  # trust X-Forwarded-For from the load balancer
        forwarded_allow_ips="*",
    )
