"""
AdaptiveDB — Streamlit Monitoring Dashboard.

Live dashboard showing:
  - Controller state (promotions, rejections, rollbacks)
  - Workload latency trends
  - Active policies
  - Drift detections
  - Net speedup over time

Run with: streamlit run analysis/dashboard.py
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import altair as alt
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import requests
import streamlit as st

# ── Page config ──────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="AdaptiveDB Monitor",
    page_icon="🧠",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Custom CSS ────────────────────────────────────────────────────────────────
st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');

    html, body, [class*="css"] {
        font-family: 'Inter', sans-serif;
    }

    .main { background: #0f1117; }

    .metric-card {
        background: linear-gradient(135deg, #1a1f2e 0%, #0f1117 100%);
        border: 1px solid #2d3748;
        border-radius: 12px;
        padding: 20px;
        text-align: center;
    }

    .metric-value {
        font-size: 2.5rem;
        font-weight: 700;
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
    }

    .metric-label {
        font-size: 0.85rem;
        color: #a0aec0;
        text-transform: uppercase;
        letter-spacing: 0.1em;
        margin-top: 4px;
    }

    .status-badge {
        display: inline-block;
        padding: 2px 10px;
        border-radius: 20px;
        font-size: 0.75rem;
        font-weight: 600;
    }
    .status-active { background: #22543d; color: #68d391; }
    .status-stale  { background: #744210; color: #f6ad55; }
    .status-rolled { background: #742a2a; color: #fc8181; }

    div[data-testid="stSidebar"] {
        background: linear-gradient(180deg, #1a1f2e 0%, #0f1117 100%);
        border-right: 1px solid #2d3748;
    }
</style>
""", unsafe_allow_html=True)


# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("## 🧠 AdaptiveDB")
    st.markdown("**Meta-Optimizer Monitor**")
    st.divider()

    prometheus_url = st.text_input("Prometheus URL", value="http://localhost:9090")
    kb_path = st.text_input("Knowledge Base Path", value="./data/knowledge_base.db")
    refresh_interval = st.slider("Auto-refresh (seconds)", 5, 60, 15)

    st.divider()
    st.markdown("### 🔧 Gate Config")
    st.markdown("**Mode**: Rule-based")
    st.markdown("**Freq threshold**: 5 q/min")
    st.markdown("**Latency threshold**: 500 ms")

    auto_refresh = st.checkbox("Auto-refresh", value=True)
    if auto_refresh:
        st.info(f"Refreshing every {refresh_interval}s")


# ── Helper: query Prometheus ──────────────────────────────────────────────────
def prom_query(url: str, query: str) -> float:
    """Query a Prometheus instant metric and return the scalar value."""
    try:
        resp = requests.get(
            f"{url}/api/v1/query",
            params={"query": query},
            timeout=3,
        )
        data = resp.json()
        results = data.get("data", {}).get("result", [])
        if results:
            return float(results[0]["value"][1])
    except Exception:
        pass
    return 0.0


def prom_range(url: str, query: str, minutes: int = 30) -> pd.DataFrame:
    """Query a Prometheus range metric and return a DataFrame."""
    try:
        end = datetime.now(timezone.utc)
        start = end - timedelta(minutes=minutes)
        resp = requests.get(
            f"{url}/api/v1/query_range",
            params={
                "query": query,
                "start": start.isoformat() + "Z",
                "end": end.isoformat() + "Z",
                "step": "15s",
            },
            timeout=5,
        )
        data = resp.json()
        results = data.get("data", {}).get("result", [])
        rows = []
        for series in results:
            for ts, val in series["values"]:
                rows.append({"timestamp": datetime.fromtimestamp(float(ts)), "value": float(val)})
        return pd.DataFrame(rows)
    except Exception:
        return pd.DataFrame(columns=["timestamp", "value"])


# ── Header ────────────────────────────────────────────────────────────────────
st.markdown("# 🧠 AdaptiveDB Control Monitor")
st.markdown(
    "_ML-driven, risk-aware meta-optimizer — asynchronous control loop monitor_",
    unsafe_allow_html=False,
)
st.divider()

# ── Key Metrics Row ───────────────────────────────────────────────────────────
col1, col2, col3, col4, col5 = st.columns(5)

opportunities = prom_query(prometheus_url, "adaptivedb_opportunities_detected_total")
promotions    = prom_query(prometheus_url, "adaptivedb_promotions_total")
rejections    = prom_query(prometheus_url, "adaptivedb_rejections_total")
rollbacks     = prom_query(prometheus_url, "adaptivedb_rollbacks_total")
active_pols   = prom_query(prometheus_url, "adaptivedb_active_policies")

with col1:
    st.metric("🔍 Opportunities", f"{int(opportunities):,}", help="Total opportunities detected by the gate")
with col2:
    st.metric("✅ Promotions", f"{int(promotions):,}", help="Candidates promoted to active policy")
with col3:
    st.metric("❌ Rejections", f"{int(rejections):,}", help="Candidates rejected (low benefit or correctness fail)")
with col4:
    st.metric("⚠️ Rollbacks", f"{int(rollbacks):,}", help="Policies rolled back due to regression")
with col5:
    st.metric("📋 Active Policies", f"{int(active_pols):,}", help="Currently active promoted policies")

st.divider()

# ── Charts Row ────────────────────────────────────────────────────────────────
chart_col1, chart_col2 = st.columns(2)

with chart_col1:
    st.subheader("📈 Workload Avg Latency (ms)")
    df_lat = prom_range(prometheus_url, "adaptivedb_workload_avg_latency_ms", minutes=30)
    if not df_lat.empty:
        fig = px.line(
            df_lat, x="timestamp", y="value",
            labels={"value": "Latency (ms)", "timestamp": "Time"},
            color_discrete_sequence=["#667eea"],
        )
        fig.update_layout(
            plot_bgcolor="#0f1117",
            paper_bgcolor="#0f1117",
            font_color="#e2e8f0",
            showlegend=False,
            margin={"t": 20, "b": 20, "l": 10, "r": 10},
        )
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("Waiting for latency data from Prometheus...")

with chart_col2:
    st.subheader("⚡ Deep Loop Duration (s)")
    df_loop = prom_range(prometheus_url, "adaptivedb_deep_loop_duration_seconds_sum", minutes=30)
    if not df_loop.empty:
        fig2 = px.area(
            df_loop, x="timestamp", y="value",
            labels={"value": "Duration (s)", "timestamp": "Time"},
            color_discrete_sequence=["#764ba2"],
        )
        fig2.update_layout(
            plot_bgcolor="#0f1117",
            paper_bgcolor="#0f1117",
            font_color="#e2e8f0",
            showlegend=False,
            margin={"t": 20, "b": 20, "l": 10, "r": 10},
        )
        st.plotly_chart(fig2, use_container_width=True)
    else:
        st.info("Waiting for loop duration data from Prometheus...")

st.divider()

# ── Knowledge Base viewer ─────────────────────────────────────────────────────
st.subheader("📚 Knowledge Base — Recent Entries")

try:
    import sqlite3
    if Path(kb_path).exists():
        conn = sqlite3.connect(kb_path)
        df_kb = pd.read_sql_query(
            "SELECT query_pattern_id, workload_regime, observed_speedup, confidence, "
            "times_applied, is_stale, created_at FROM kb_entries ORDER BY created_at DESC LIMIT 50",
            conn,
        )
        conn.close()
        if not df_kb.empty:
            df_kb["is_stale"] = df_kb["is_stale"].map({0: "✅ Active", 1: "⚠️ Stale"})
            df_kb["observed_speedup"] = df_kb["observed_speedup"].map(lambda x: f"{x:.3f}")
            df_kb["confidence"] = df_kb["confidence"].map(lambda x: f"{x:.2f}")
            st.dataframe(df_kb, use_container_width=True)
        else:
            st.info("No knowledge base entries yet.")
    else:
        st.info(f"Knowledge base not found at `{kb_path}`. Start the controller to create it.")
except Exception as e:
    st.warning(f"Could not read knowledge base: {e}")

st.divider()

# ── Architecture reminder ─────────────────────────────────────────────────────
with st.expander("📐 System Architecture"):
    st.markdown("""
    ```
    Application SQL
           │
           ▼
    ┌─────────────────────┐
    │  Native DBMS Path   │  ← Fast path (always runs natively)
    │  PostgreSQL 16/17   │
    └────────┬────────────┘
             │ Telemetry (pg_stat_statements + EXPLAIN ANALYZE)
             ▼
    ┌────────────────────────────────────────────┐
    │         Adaptive Intelligence Plane        │
    │   1. Telemetry Collector (warm loop)        │
    │   2. Workload Classifier + Drift Detector   │
    │   3. Opportunity Gate ← CORE NOVELTY        │
    │   4. Cost/Benefit Estimator                 │
    │   5. Hint Searcher (candidate generation)   │
    │   6. Shadow Executor + Correctness Checker  │
    │   7. Promotion Controller + Rollback Mgr    │
    └────────────────────────────────────────────┘
             │ Validated policies (SQLite KB)
             ▼
      Optimization Knowledge Base
    ```
    """)

# ── Auto-refresh ──────────────────────────────────────────────────────────────
if auto_refresh:
    time.sleep(refresh_interval)
    st.rerun()
