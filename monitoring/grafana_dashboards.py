#!/usr/bin/env python3
"""
Yapily Open Banking Platform — Grafana Dashboard Provisioner
Creates dashboards tracking API availability, P95 latency, error budgets, and database health.

Usage:
  python grafana_dashboards.py --grafana-url http://grafana.monitoring.svc:3000 --api-key <key>
"""

import argparse
import json
import requests
import sys
from typing import Any


def create_panel(title: str, expr: str, panel_type: str = "timeseries",
                 unit: str = "short", thresholds: list | None = None,
                 row: int = 0, col: int = 0, w: int = 12, h: int = 8) -> dict[str, Any]:
    panel = {
        "title": title,
        "type": panel_type,
        "gridPos": {"x": col * 12, "y": row * 8, "w": w, "h": h},
        "fieldConfig": {
            "defaults": {
                "unit": unit,
                "custom": {"lineWidth": 2, "fillOpacity": 10},
            }
        },
        "targets": [{
            "expr": expr,
            "legendFormat": "{{instance}}",
            "refId": "A"
        }],
    }
    if thresholds:
        panel["fieldConfig"]["defaults"]["thresholds"] = {
            "mode": "absolute",
            "steps": thresholds
        }
        panel["fieldConfig"]["defaults"]["color"] = {"mode": "thresholds"}
    return panel


def create_stat_panel(title: str, expr: str, unit: str = "short",
                      thresholds: list | None = None, row: int = 0, col: int = 0) -> dict[str, Any]:
    panel = create_panel(title, expr, "stat", unit, thresholds, row, col, w=6, h=4)
    panel["options"] = {"reduceOptions": {"calcs": ["lastNotNull"]}, "orientation": "auto"}
    return panel


YAPILY_DASHBOARD = {
    "title": "Yapily Open Banking Platform",
    "uid": "yapily-platform-overview",
    "tags": ["yapily", "open-banking", "platform"],
    "timezone": "UTC",
    "refresh": "30s",
    "time": {"from": "now-1h", "to": "now"},
    "panels": [
        # ── Row 0: API Availability ──────────────────────────────────────────
        create_stat_panel(
            title="API Availability (1h)",
            expr='sum(rate(http_requests_total{job="yapily-api",code=~"2.."}[1h])) / sum(rate(http_requests_total{job="yapily-api"}[1h])) * 100',
            unit="percent",
            thresholds=[
                {"value": None, "color": "red"},
                {"value": 99.0, "color": "yellow"},
                {"value": 99.9, "color": "green"},
            ],
            row=0, col=0
        ),
        create_stat_panel(
            title="Error Rate (5m)",
            expr='sum(rate(http_requests_total{job="yapily-api",code=~"5.."}[5m])) / sum(rate(http_requests_total{job="yapily-api"}[5m])) * 100',
            unit="percent",
            thresholds=[
                {"value": None, "color": "green"},
                {"value": 0.1, "color": "yellow"},
                {"value": 1.0, "color": "red"},
            ],
            row=0, col=1
        ),
        create_stat_panel(
            title="P95 Latency (5m)",
            expr='histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket{job="yapily-api"}[5m])) by (le)) * 1000',
            unit="ms",
            thresholds=[
                {"value": None, "color": "green"},
                {"value": 200, "color": "yellow"},
                {"value": 500, "color": "red"},
            ],
            row=0, col=2
        ),
        create_stat_panel(
            title="Request Rate (5m)",
            expr='sum(rate(http_requests_total{job="yapily-api"}[5m]))',
            unit="reqps",
            row=0, col=3
        ),

        # ── Row 1: Error Budget ───────────────────────────────────────────────
        {
            "title": "Error Budget — API Availability (SLO 99.9%)",
            "type": "gauge",
            "gridPos": {"x": 0, "y": 8, "w": 12, "h": 6},
            "fieldConfig": {
                "defaults": {
                    "unit": "percent",
                    "min": 0, "max": 100,
                    "thresholds": {
                        "mode": "absolute",
                        "steps": [
                            {"value": None, "color": "red"},
                            {"value": 10, "color": "yellow"},
                            {"value": 25, "color": "green"},
                        ]
                    }
                }
            },
            "options": {"reduceOptions": {"calcs": ["lastNotNull"]}},
            "targets": [{
                "expr": '(1 - (sum(rate(http_requests_total{job="yapily-api",code=~"5.."}[30d])) / sum(rate(http_requests_total{job="yapily-api"}[30d])))) / (1 - 0.999) * 100',
                "refId": "A",
                "legendFormat": "Error Budget Remaining"
            }]
        },
        {
            "title": "P95 Latency — Bank API Calls (ms)",
            "type": "timeseries",
            "gridPos": {"x": 12, "y": 8, "w": 12, "h": 6},
            "fieldConfig": {"defaults": {"unit": "ms"}},
            "targets": [{
                "expr": 'histogram_quantile(0.95, sum(rate(bank_api_request_duration_seconds_bucket[5m])) by (le, bank_id)) * 1000',
                "legendFormat": "{{bank_id}}",
                "refId": "A"
            }]
        },

        # ── Row 2: Database Health ────────────────────────────────────────────
        create_panel(
            title="PostgreSQL Active Connections",
            expr='pg_stat_database_numbackends{datname="yapily_banking"}',
            unit="short",
            thresholds=[
                {"value": None, "color": "green"},
                {"value": 80, "color": "yellow"},
                {"value": 100, "color": "red"},
            ],
            row=2, col=0
        ),
        create_panel(
            title="PostgreSQL Replication Lag (seconds)",
            expr='pg_replication_slots_confirmed_flush_lsn - pg_replication_slots_restart_lsn',
            unit="s",
            thresholds=[
                {"value": None, "color": "green"},
                {"value": 10, "color": "yellow"},
                {"value": 30, "color": "red"},
            ],
            row=2, col=1
        ),

        # ── Row 3: Infrastructure ─────────────────────────────────────────────
        create_panel(
            title="EKS Node CPU Utilisation (%)",
            expr='100 - (avg by (node) (rate(node_cpu_seconds_total{mode="idle"}[5m])) * 100)',
            unit="percent",
            row=3, col=0
        ),
        create_panel(
            title="EKS Node Memory Utilisation (%)",
            expr='100 * (1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes))',
            unit="percent",
            row=3, col=1
        ),
    ]
}

DB_BACKUP_DASHBOARD = {
    "title": "Yapily — Database Backup Status",
    "uid": "yapily-db-backups",
    "tags": ["yapily", "database", "backups"],
    "timezone": "UTC",
    "panels": [
        {
            "title": "Last Successful Backup Age (hours)",
            "type": "stat",
            "gridPos": {"x": 0, "y": 0, "w": 8, "h": 4},
            "fieldConfig": {
                "defaults": {
                    "unit": "h",
                    "thresholds": {
                        "mode": "absolute",
                        "steps": [
                            {"value": None, "color": "green"},
                            {"value": 25, "color": "yellow"},
                            {"value": 49, "color": "red"},
                        ]
                    }
                }
            },
            "targets": [{
                "expr": '(time() - yapily_db_last_backup_success_timestamp) / 3600',
                "refId": "A"
            }]
        },
        {
            "title": "Backup Duration History (minutes)",
            "type": "timeseries",
            "gridPos": {"x": 8, "y": 0, "w": 16, "h": 4},
            "fieldConfig": {"defaults": {"unit": "m"}},
            "targets": [{
                "expr": 'yapily_db_backup_duration_seconds / 60',
                "legendFormat": "Backup Duration",
                "refId": "A"
            }]
        },
    ]
}


def push_dashboard(grafana_url: str, api_key: str, dashboard: dict) -> dict:
    payload = {
        "dashboard": dashboard,
        "folderId": 0,
        "overwrite": True,
    }
    resp = requests.post(
        f"{grafana_url}/api/dashboards/db",
        json=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()


def create_alert_rules(grafana_url: str, api_key: str) -> None:
    """Create Grafana alerting rules for critical Yapily platform metrics."""
    alerts = [
        {
            "name": "Yapily API Availability Below SLO",
            "condition": "A",
            "data": [{
                "refId": "A",
                "queryType": "instant",
                "expr": 'sum(rate(http_requests_total{job="yapily-api",code=~"5.."}[5m])) / sum(rate(http_requests_total{job="yapily-api"}[5m])) * 100 > 0.1'
            }],
            "for": "5m",
            "labels": {"severity": "critical", "team": "platform"},
            "annotations": {
                "summary": "Yapily API error rate exceeds 0.1% SLO threshold",
                "runbook": "https://wiki.yapily.com/runbooks/api-error-rate-high",
            }
        },
        {
            "name": "P95 Latency Exceeds 500ms",
            "condition": "A",
            "data": [{
                "refId": "A",
                "queryType": "instant",
                "expr": 'histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket{job="yapily-api"}[5m])) by (le)) * 1000 > 500'
            }],
            "for": "2m",
            "labels": {"severity": "warning", "team": "platform"},
            "annotations": {"summary": "P95 API latency exceeds 500ms"}
        },
        {
            "name": "PostgreSQL Replication Lag Critical",
            "condition": "A",
            "data": [{
                "refId": "A",
                "queryType": "instant",
                "expr": 'pg_replication_slots_confirmed_flush_lsn - pg_replication_slots_restart_lsn > 30'
            }],
            "for": "5m",
            "labels": {"severity": "critical", "team": "platform"},
            "annotations": {"summary": "PostgreSQL replica lag > 30 seconds — DR risk"}
        },
    ]

    for alert in alerts:
        resp = requests.post(
            f"{grafana_url}/api/v1/provisioning/alert-rules",
            json=alert,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            timeout=30,
        )
        if resp.status_code == 201:
            print(f"  ✓ Alert rule created: {alert['name']}")
        else:
            print(f"  WARNING: Alert rule creation returned {resp.status_code}: {resp.text}")


def main():
    parser = argparse.ArgumentParser(description="Yapily Grafana dashboard provisioner")
    parser.add_argument("--grafana-url", default="http://localhost:3000")
    parser.add_argument("--api-key", required=True, help="Grafana service account token")
    parser.add_argument("--dashboards-only", action="store_true", help="Skip alert rule creation")
    args = parser.parse_args()

    print(f"=== Provisioning Yapily Grafana Dashboards @ {args.grafana_url} ===")

    for dashboard in [YAPILY_DASHBOARD, DB_BACKUP_DASHBOARD]:
        result = push_dashboard(args.grafana_url, args.api_key, dashboard)
        print(f"  ✓ {dashboard['title']}: {result.get('url', 'created')}")

    if not args.dashboards_only:
        print("\nCreating alert rules...")
        create_alert_rules(args.grafana_url, args.api_key)

    print("\n✓ Grafana provisioning complete")
    print(f"  Dashboards: {args.grafana_url}/dashboards")


if __name__ == "__main__":
    main()
