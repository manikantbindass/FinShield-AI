"""Verify the local Compose request, metrics, dashboard and trace pipeline."""

import base64
import json
import os
import subprocess
from contextlib import suppress
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def request_id() -> str:
    try:
        with urlopen("http://localhost:3000/api/v1/auth/me", timeout=5):
            raise RuntimeError("Expected the unauthenticated request to return 401")
    except HTTPError as error:
        identifier = error.headers.get("X-Request-ID")
        if error.code != 401 or not identifier:
            raise RuntimeError("Expected a 401 response with a request ID") from error
        return identifier


def grafana(path: str, headers: dict[str, str]):
    request = Request(f"http://localhost:3001{path}", headers=headers)
    with urlopen(request, timeout=5) as response:
        return json.load(response)


def check_metrics(headers):
    dashboard = grafana("/api/dashboards/uid/finshield-api", headers)
    if dashboard["dashboard"]["uid"] != "finshield-api":
        raise RuntimeError("FinShield dashboard was not provisioned")
    query = urlencode({"query": 'finshield_http_requests_total{route="/v1/auth/me",status="401"}'})
    data = grafana(f"/api/datasources/proxy/uid/finshield-prometheus/api/v1/query?{query}", headers)
    return any(float(row["value"][1]) >= 1 for row in data["data"]["result"])


def check_trace(identifier):
    logs = subprocess.run(
        [
            "docker",
            "compose",
            "--profile",
            "observability",
            "logs",
            "--since",
            "5m",
            "api",
            "collector",
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    ).stdout
    api_log = any(
        "api-" in line and f'"request_id": "{identifier}"' in line and '"trace_id":' in line
        for line in logs.splitlines()
    )
    collected = any(
        "collector-" in line and "finshield.request_id" in line and identifier in line
        for line in logs.splitlines()
    )
    return api_log and collected


def main():
    auth = base64.b64encode(f"admin:{os.environ['GRAFANA_PASSWORD']}".encode()).decode()
    headers = {"Authorization": f"Basic {auth}"}
    identifier = request_id()
    deadline = monotonic() + 60
    metric_found = trace_found = False
    while monotonic() < deadline:
        # Provisioning and the first Prometheus scrape can lag behind Compose startup.
        with suppress(URLError, TimeoutError):
            metric_found = metric_found or check_metrics(headers)
        trace_found = trace_found or check_trace(identifier)
        if metric_found and trace_found:
            print(f"Grafana dashboard, Prometheus metric, and OTLP trace verified for {identifier}")
            return
        sleep(2)
    raise SystemExit(
        f"Observability check timed out: Grafana metric={metric_found}, trace={trace_found}"
    )


if __name__ == "__main__":
    main()
