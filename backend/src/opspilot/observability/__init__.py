"""Metrics (Prometheus), traces (OpenTelemetry) and the dashboards built on them.

metrics.py    every metric OpsPilot exports, in one place
http.py       request metrics middleware and the /metrics endpoint
tracing.py    OpenTelemetry setup for the API and the worker, and span helpers
dashboards.py the Grafana dashboard, as code (python -m opspilot.cli dashboards)
"""
