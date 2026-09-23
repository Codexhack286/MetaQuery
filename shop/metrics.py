"""AdaptiveShop Prometheus metrics (shop_* namespace).

Conventions follow adaptivedb/telemetry/prometheus_exporter.py:
module-level Counter/Histogram objects, incremented at the call site.
Served at GET /metrics by shop/routers/metrics.py — the existing
monitoring/prometheus.yml job already scrapes :8000/metrics.
"""
from __future__ import annotations

from prometheus_client import Counter, Histogram

http_requests_total = Counter(
    "shop_http_requests_total",
    "HTTP requests served by AdaptiveShop",
    ["method", "route", "status"],
)

orders_placed_total = Counter(
    "shop_orders_placed_total",
    "Orders successfully placed via checkout",
)

checkout_failures_total = Counter(
    "shop_checkout_failures_total",
    "Failed checkout attempts",
    ["reason"],
)

optimize_runs_total = Counter(
    "shop_optimize_runs_total",
    "Shadow optimize demo runs",
    ["verdict"],
)

checkout_duration_seconds = Histogram(
    "shop_checkout_duration_seconds",
    "Checkout handler duration in seconds",
    buckets=[0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0],
)
