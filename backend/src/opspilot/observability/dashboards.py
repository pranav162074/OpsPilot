"""The Grafana dashboard, as code.

Panels are declared here in a few lines each and rendered to the JSON Grafana loads
(observability/grafana/dashboards/opspilot.json, provisioned by docker compose). Nobody edits
the JSON by hand: it's generated, committed, and checked in CI to match this file, and every
metric a query uses is checked to exist (tests/test_observability.py). A renamed metric
breaks the build, not the dashboard during an incident.

    uv run python -m opspilot.cli dashboards           # write the JSON
    uv run python -m opspilot.cli dashboards --check   # fail if it's out of date
"""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

DASHBOARD_UID = "opspilot-overview"
# Repository root / observability / grafana / dashboards
DASHBOARD_PATH = (
    Path(__file__).resolve().parents[4] / "observability" / "grafana" / "dashboards"
) / "opspilot.json"

DATASOURCE = {"type": "prometheus", "uid": "${datasource}"}
WIDTH = 24  # Grafana's grid is 24 columns wide

Unit = Literal["short", "percentunit", "s", "reqps", "ops", "currencyUSD", "none", "tokens"]


@dataclass
class Query:
    expr: str
    legend: str = ""
    # Exemplars: dots on the graph linking samples to their traces
    exemplar: bool = False


@dataclass
class Panel:
    title: str
    queries: list[Query]
    unit: Unit = "short"
    kind: Literal["timeseries", "stat"] = "timeseries"
    description: str = ""
    width: int = 8
    height: int = 8
    # Stat panels: (value, color) steps, lowest first
    thresholds: list[tuple[float | None, str]] = field(default_factory=list)
    stacked: bool = False
    decimals: int | None = None


@dataclass
class Row:
    title: str
    panels: list[Panel]


def q(expr: str, legend: str = "", exemplar: bool = False) -> Query:
    # One line per query in the JSON; the source here can be laid out for reading
    return Query(re.sub(r"\s+", " ", expr).strip(), legend, exemplar)


def quantile(level: float, metric: str, by: str | None = None, selector: str = "") -> str:
    labels = f"le, {by}" if by else "le"
    return (
        f"histogram_quantile({level}, sum by ({labels}) "
        f"(rate({metric}_bucket{selector}[$__rate_interval])))"
    )


ROWS: list[Row] = [
    Row(
        "API",
        [
            Panel(
                "Requests per second",
                [
                    q(
                        "sum by (route) (rate(opspilot_http_requests_total[$__rate_interval]))",
                        "{{route}}",
                    )
                ],
                unit="reqps",
                stacked=True,
            ),
            Panel(
                "Server errors (5xx share)",
                [
                    q(
                        """sum(rate(opspilot_http_requests_total{status=~"5.."}[$__rate_interval]))
                        / sum(rate(opspilot_http_requests_total[$__rate_interval]))""",
                        "5xx",
                    )
                ],
                unit="percentunit",
                description="Share of requests answered with a 5xx. 4xx are the caller's "
                "doing and left out.",
            ),
            Panel(
                "Latency p50 / p95 / p99",
                [
                    q(
                        quantile(level, "opspilot_http_request_duration_seconds"),
                        f"p{int(level * 100)}",
                        exemplar=level == 0.99,
                    )
                    for level in (0.5, 0.95, 0.99)
                ],
                unit="s",
                description="All routes, to the last byte (streams included). The dots are "
                "exemplars: click one to open that request's trace.",
            ),
            Panel(
                "Slowest routes (p95)",
                [
                    q(
                        "topk(5, "
                        + quantile(0.95, "opspilot_http_request_duration_seconds", "route")
                        + ")",
                        "{{route}}",
                    )
                ],
                unit="s",
                width=12,
            ),
            Panel(
                "Requests in flight",
                [q("sum(opspilot_http_requests_in_flight)", "in flight")],
                width=12,
                description="Streams (SSE investigations) hold a request open for the whole run.",
            ),
        ],
    ),
    Row(
        "Model: tokens and cost",
        [
            Panel(
                "Spend, last 24 h",
                [q("sum(increase(opspilot_llm_cost_usd_total[24h]))", "USD")],
                unit="currencyUSD",
                kind="stat",
                width=6,
                decimals=2,
                description="List-price cost of finished investigations (LLM_*_USD_PER_MTOK).",
                thresholds=[(None, "green"), (5, "orange"), (20, "red")],
            ),
            Panel(
                "Cost per investigation",
                [
                    q(
                        """sum(increase(opspilot_llm_cost_usd_total[$__range]))
                            / sum(increase(opspilot_investigations_total{outcome="completed"}[$__range]))""",
                        "USD",
                    )
                ],
                unit="currencyUSD",
                kind="stat",
                width=6,
                decimals=4,
            ),
            Panel(
                "Tokens per minute",
                [
                    q(
                        "sum by (type) (rate(opspilot_llm_tokens_total[$__rate_interval])) * 60",
                        "{{type}}",
                    )
                ],
                width=12,
                stacked=True,
            ),
            Panel(
                "Tokens by agent step",
                [
                    q(
                        "sum by (node) (increase(opspilot_llm_tokens_total[$__rate_interval]))",
                        "{{node}}",
                    )
                ],
                stacked=True,
                description="Which steps of the agent spend the tokens: plan, verify, answer, "
                "review...",
            ),
            Panel(
                "Model call latency p95",
                [q(quantile(0.95, "opspilot_llm_call_duration_seconds", "node"), "{{node}}")],
                unit="s",
            ),
            Panel(
                "Model calls per minute",
                [
                    q(
                        "sum by (model) (rate(opspilot_llm_calls_total[$__rate_interval])) * 60",
                        "{{model}}",
                    )
                ],
            ),
        ],
    ),
    Row(
        "Agent",
        [
            Panel(
                "Investigations by outcome",
                [
                    q(
                        """sum by (outcome) (increase(opspilot_investigations_total[$__rate_interval]))""",
                        "{{outcome}}",
                    )
                ],
                stacked=True,
            ),
            Panel(
                "Investigation duration p50 / p95",
                [
                    q(
                        quantile(0.5, "opspilot_investigation_duration_seconds", "strategy"),
                        "p50 {{strategy}}",
                    ),
                    q(
                        quantile(0.95, "opspilot_investigation_duration_seconds", "strategy"),
                        "p95 {{strategy}}",
                    ),
                ],
                unit="s",
            ),
            Panel(
                "Tool errors",
                [
                    q(
                        """sum by (tool) (rate(opspilot_agent_tool_calls_total{outcome="error"}[$__rate_interval]))
                            / sum by (tool) (rate(opspilot_agent_tool_calls_total[$__rate_interval]))""",
                        "{{tool}}",
                    )
                ],
                unit="percentunit",
                description="Share of each tool's calls that failed (a telemetry source down, "
                "a timeout...).",
            ),
            Panel(
                "Invented citations",
                [
                    q(
                        """sum(increase(opspilot_investigation_invalid_citations_total[$__rate_interval]))""",
                        "removed",
                    )
                ],
                width=12,
                description="Citations to passages the agent never retrieved, removed from "
                "answers. Should be zero; a rise means a prompt or model change made it worse.",
            ),
            Panel(
                "Budget reached",
                [
                    q(
                        """sum(increase(opspilot_investigation_budget_exhausted_total[$__rate_interval]))""",
                        "runs",
                    )
                ],
                width=12,
                description="Runs that hit AGENT_TOKEN_BUDGET and answered with what they had.",
            ),
        ],
    ),
    Row(
        "Retrieval",
        [
            Panel(
                "Hit rate",
                [
                    q(
                        """sum(rate(opspilot_retrieval_queries_total{outcome="hit"}[$__range]))
                        / sum(rate(opspilot_retrieval_queries_total[$__range]))""",
                        "hit rate",
                    )
                ],
                unit="percentunit",
                kind="stat",
                width=6,
                description="Searches that found at least one passage.",
                thresholds=[(None, "red"), (0.8, "orange"), (0.95, "green")],
            ),
            Panel(
                "Citation rate",
                [
                    q(
                        """sum(increase(opspilot_investigation_passages_total{kind="cited"}[$__range]))
                            / sum(increase(opspilot_investigation_passages_total{kind="retrieved"}[$__range]))""",
                        "cited / retrieved",
                    )
                ],
                unit="percentunit",
                kind="stat",
                width=6,
                description="Of the passages the agent's searches found, the share its answers "
                "cited. Low: retrieval is finding plenty, little of it useful.",
            ),
            Panel(
                "Hit rate by caller",
                [
                    q(
                        """sum by (caller) (rate(opspilot_retrieval_queries_total{outcome="hit"}[$__rate_interval]))
                            / sum by (caller) (rate(opspilot_retrieval_queries_total[$__rate_interval]))""",
                        "{{caller}}",
                    )
                ],
                unit="percentunit",
                width=12,
            ),
            Panel(
                "Search latency p95",
                [q(quantile(0.95, "opspilot_retrieval_duration_seconds", "mode"), "{{mode}}")],
                unit="s",
            ),
            Panel(
                "Query embedding cache",
                [
                    q(
                        """sum(rate(opspilot_embedding_cache_requests_total{outcome="hit"}[$__rate_interval]))
                        / sum(rate(opspilot_embedding_cache_requests_total[$__rate_interval]))""",
                        "hit ratio",
                    )
                ],
                unit="percentunit",
                description="Each hit is an embedding API call not made.",
            ),
            Panel(
                "Re-ranking failures",
                [
                    q(
                        "sum(increase(opspilot_retrieval_rerank_failures_total[$__rate_interval]))",
                        "failures",
                    )
                ],
            ),
        ],
    ),
    Row(
        "Worker",
        [
            Panel(
                "Tasks by outcome",
                [
                    q(
                        """sum by (outcome) (rate(opspilot_worker_tasks_total[$__rate_interval]))
                            * 60""",
                        "{{outcome}}",
                    )
                ],
                stacked=True,
                description="Per minute. Retries are normal (a rate limit); failures go to the "
                "dead-letter queue.",
            ),
            Panel(
                "Task duration p95",
                [
                    q(
                        quantile(0.95, "opspilot_worker_task_duration_seconds", "task"),
                        "{{task}}",
                    )
                ],
                unit="s",
            ),
            Panel(
                "Documents ingested",
                [
                    q(
                        """sum by (outcome) (increase(opspilot_ingestion_documents_total[$__rate_interval]))""",
                        "{{outcome}}",
                    )
                ],
                stacked=True,
            ),
        ],
    ),
]


def _panel_json(panel: Panel, panel_id: int, x: int, y: int) -> dict[str, Any]:
    defaults: dict[str, Any] = {"unit": panel.unit}
    if panel.decimals is not None:
        defaults["decimals"] = panel.decimals
    if panel.thresholds:
        defaults["thresholds"] = {
            "mode": "absolute",
            "steps": [{"value": value, "color": color} for value, color in panel.thresholds],
        }
    if panel.kind == "timeseries":
        defaults["custom"] = {
            "drawStyle": "line",
            "lineWidth": 1,
            "fillOpacity": 20 if panel.stacked else 0,
            "stacking": {"mode": "normal" if panel.stacked else "none", "group": "A"},
            "showPoints": "never",
        }
        if panel.unit == "percentunit":
            defaults["min"] = 0
            defaults["max"] = 1
    options: dict[str, Any] = (
        {
            "legend": {"displayMode": "list", "placement": "bottom", "showLegend": True},
            "tooltip": {"mode": "multi", "sort": "desc"},
        }
        if panel.kind == "timeseries"
        else {
            "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
            "colorMode": "value",
            "graphMode": "none",
            "textMode": "value",
        }
    )
    return {
        "id": panel_id,
        "type": panel.kind,
        "title": panel.title,
        "description": panel.description,
        "datasource": DATASOURCE,
        "gridPos": {"x": x, "y": y, "w": panel.width, "h": panel.height},
        "fieldConfig": {"defaults": defaults, "overrides": []},
        "options": options,
        "targets": [
            {
                "refId": chr(ord("A") + index),
                "datasource": DATASOURCE,
                "expr": query.expr,
                "legendFormat": query.legend or "__auto",
                "exemplar": query.exemplar,
                "range": True,
                **({"instant": True, "range": False} if panel.kind == "stat" else {}),
            }
            for index, query in enumerate(panel.queries)
        ],
    }


def build_dashboard(rows: list[Row] | None = None) -> dict[str, Any]:
    """Lays the rows out on Grafana's 24-column grid, left to right, wrapping."""
    panels: list[dict[str, Any]] = []
    next_id = 1
    y = 0
    for row in rows or ROWS:
        panels.append(
            {
                "id": next_id,
                "type": "row",
                "title": row.title,
                "collapsed": False,
                "gridPos": {"x": 0, "y": y, "w": WIDTH, "h": 1},
                "panels": [],
            }
        )
        next_id += 1
        y += 1
        x = 0
        line_height = 0
        for panel in row.panels:
            if x + panel.width > WIDTH:
                x, y = 0, y + line_height
                line_height = 0
            panels.append(_panel_json(panel, next_id, x, y))
            next_id += 1
            x += panel.width
            line_height = max(line_height, panel.height)
        y += line_height
    return {
        "uid": DASHBOARD_UID,
        "title": "OpsPilot",
        "description": "Generated by opspilot/observability/dashboards.py; edit that, not this.",
        "tags": ["opspilot", "generated"],
        "editable": False,
        "timezone": "browser",
        "refresh": "30s",
        "schemaVersion": 41,
        "time": {"from": "now-6h", "to": "now"},
        "graphTooltip": 1,  # shared crosshair across panels
        "templating": {
            "list": [
                {
                    "name": "datasource",
                    "label": "Prometheus",
                    "type": "datasource",
                    "query": "prometheus",
                    "current": {},
                    "hide": 0,
                }
            ]
        },
        "annotations": {"list": []},
        "links": [],
        "panels": panels,
    }


def render() -> str:
    return json.dumps(build_dashboard(), indent=2, sort_keys=True) + "\n"


def queries(dashboard: dict[str, Any]) -> list[str]:
    return [target["expr"] for panel in dashboard["panels"] for target in panel.get("targets", [])]


METRIC = re.compile(r"\bopspilot_[a-z0-9_]+")


def metrics_used(expressions: list[str]) -> set[str]:
    return {name for expr in expressions for name in METRIC.findall(expr)}
