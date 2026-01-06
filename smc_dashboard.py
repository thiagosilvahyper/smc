#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
smc_dashboard.py — FastAPI Dashboard para SuperMemoriaCore v1.3
Visualização de métricas, health checks e Prometheus scrape endpoint.
"""

import os
import asyncio
import logging
from datetime import datetime
from typing import Dict, Any, Optional

from fastapi import FastAPI, HTTPException, Depends
from fastapi.responses import JSONResponse, HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
import uvicorn

# Prometheus metrics
from prometheus_client import Counter, Gauge, Histogram, generate_latest, CollectorRegistry, REGISTRY

# Importar gRPC client
import grpc
from smc_pb2 import GetMetricsRequest, StreamMetricsRequest
from smc_pb2_grpc import SuperMemoriaCoreStub

# ============================================================================
# Configuration
# ============================================================================

GRPC_HOST = os.getenv("SMC_GRPC_HOST", "localhost")
GRPC_PORT = int(os.getenv("SMC_GRPC_PORT", 50051))
DASHBOARD_HOST = os.getenv("DASHBOARD_HOST", "0.0.0.0")
DASHBOARD_PORT = int(os.getenv("DASHBOARD_PORT", 8000))

# ============================================================================
# Logging
# ============================================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

# ============================================================================
# Prometheus Metrics
# ============================================================================

registry = CollectorRegistry()

# Counters
grpc_requests_total = Counter(
    "smc_grpc_requests_total",
    "Total gRPC requests",
    registry=registry,
)
grpc_errors_total = Counter(
    "smc_grpc_errors_total",
    "Total gRPC errors",
    registry=registry,
)

# Gauges
ddr_used_bytes = Gauge(
    "smc_ddr_used_bytes",
    "DDR memory used (bytes)",
    registry=registry,
)
hot_blocks = Gauge(
    "smc_hot_blocks",
    "Number of blocks in HOT tier",
    registry=registry,
)
warm_blocks = Gauge(
    "smc_warm_blocks",
    "Number of blocks in WARM tier",
    registry=registry,
)
cold_blocks = Gauge(
    "smc_cold_blocks",
    "Number of blocks in COLD tier",
    registry=registry,
)
avg_debt = Gauge(
    "smc_avg_debt",
    "Average debt (0-1)",
    registry=registry,
)
avg_emi = Gauge(
    "smc_avg_emi",
    "Average EMI frequency (0-1)",
    registry=registry,
)
spike_count = Gauge(
    "smc_spikes",
    "Number of latency spikes detected",
    registry=registry,
)

# Histograms
latency_us = Histogram(
    "smc_latency_us",
    "Access latency (microseconds)",
    buckets=(1, 10, 100, 1000, 10000, 100000),
    registry=registry,
)

# ============================================================================
# FastAPI Application
# ============================================================================

app = FastAPI(
    title="SuperMemoriaCore Dashboard",
    description="Real-time cache monitoring and metrics",
    version="1.3",
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ============================================================================
# gRPC Client
# ============================================================================

async def get_grpc_stub() -> SuperMemoriaCoreStub:
    """Obter stub gRPC com reconexão automática."""
    channel = grpc.aio.secure_channel(
        f"{GRPC_HOST}:{GRPC_PORT}",
        grpc.local_channel_credentials(),
    )
    return SuperMemoriaCoreStub(channel)

# ============================================================================
# Routes
# ============================================================================

@app.get("/health", tags=["Health"])
async def health() -> Dict[str, Any]:
    """Health check endpoint (Kubernetes-compatible)."""
    try:
        stub = await get_grpc_stub()
        # Tentar fazer um request simples para validar conexão
        request = GetMetricsRequest()
        response = await stub.GetMetrics(request, timeout=2)
        return {
            "status": "healthy",
            "service": "smc-dashboard",
            "timestamp": datetime.utcnow().isoformat(),
            "grpc_connected": True,
        }
    except Exception as e:
        logger.warning(f"Health check failed: {e}")
        return {
            "status": "unhealthy",
            "service": "smc-dashboard",
            "timestamp": datetime.utcnow().isoformat(),
            "grpc_connected": False,
            "error": str(e),
        }

@app.get("/metrics", tags=["Prometheus"])
async def metrics() -> HTMLResponse:
    """Prometheus metrics endpoint."""
    try:
        stub = await get_grpc_stub()
        request = GetMetricsRequest()
        response = await stub.GetMetrics(request, timeout=2)

        # Atualizar métricas
        ddr_used_bytes.set(response.ddr_used_bytes)
        hot_blocks.set(response.hot_blocks)
        warm_blocks.set(response.warm_blocks)
        cold_blocks.set(response.cold_blocks)
        avg_debt.set(response.avg_debt)
        avg_emi.set(response.avg_emi)
        spike_count.set(response.spikes)
        latency_us.observe(response.avg_latency_us)

        # Gerar output Prometheus
        return HTMLResponse(
            generate_latest(registry),
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )
    except Exception as e:
        logger.error(f"Metrics collection error: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/stats", tags=["API"])
async def get_stats() -> Dict[str, Any]:
    """Get detailed statistics from SMC core."""
    try:
        stub = await get_grpc_stub()
        request = GetMetricsRequest()
        response = await stub.GetMetrics(request, timeout=2)

        return {
            "timestamp_us": response.timestamp_us,
            "blocks": {
                "total": response.blocks,
                "hot": response.hot_blocks,
                "warm": response.warm_blocks,
                "cold": response.cold_blocks,
            },
            "memory": {
                "hot_bytes": response.hot_bytes,
                "warm_bytes": response.warm_bytes,
                "ddr_used_bytes": response.ddr_used_bytes,
            },
            "latency": {
                "avg_us": response.avg_latency_us,
                "p95_us": response.p95_latency_us,
                "p99_us": response.p99_latency_us,
            },
            "health": {
                "avg_debt": response.avg_debt,
                "avg_emi": response.avg_emi,
                "spikes": response.spikes,
                "crc_fails": response.crc_fails,
            },
            "service": {
                "requests": response.service_requests,
                "errors": response.service_errors,
            },
        }
    except Exception as e:
        logger.error(f"Stats collection error: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/dashboard", tags=["API"])
async def get_dashboard_data() -> Dict[str, Any]:
    """Get dashboard-friendly data."""
    try:
        stats = await get_stats()
        return {
            "timestamp": datetime.utcnow().isoformat(),
            "system": {
                "status": "operational",
                "uptime_seconds": 0,  # Implementar tracking
            },
            "cache": {
                "utilization": {
                    "hot_percent": (
                        (stats["memory"]["hot_bytes"] / (512 * 1024 * 1024)) * 100
                        if stats["memory"]["hot_bytes"] > 0
                        else 0
                    ),
                    "warm_percent": (
                        (stats["memory"]["warm_bytes"] / (512 * 1024 * 1024)) * 100
                        if stats["memory"]["warm_bytes"] > 0
                        else 0
                    ),
                },
                "distribution": stats["blocks"],
            },
            "performance": stats["latency"],
            "quality": stats["health"],
        }
    except Exception as e:
        logger.error(f"Dashboard data error: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/", tags=["UI"])
async def root() -> HTMLResponse:
    """Minimal HTML dashboard."""
    html = """
    <!DOCTYPE html>
    <html>
    <head>
        <title>SuperMemoriaCore Dashboard</title>
        <style>
            body { font-family: Arial, sans-serif; margin: 20px; background: #1a1a1a; color: #fff; }
            .container { max-width: 1200px; margin: 0 auto; }
            h1 { color: #00d4ff; }
            .card { background: #2a2a2a; padding: 20px; margin: 10px 0; border-radius: 8px; }
            .metric { display: inline-block; margin: 10px; padding: 10px; background: #0a0a0a; border-radius: 4px; min-width: 200px; }
            .metric-value { font-size: 24px; font-weight: bold; color: #00d4ff; }
            .metric-label { font-size: 12px; color: #888; }
            .links { margin: 20px 0; }
            .links a { color: #00d4ff; text-decoration: none; margin-right: 20px; }
            .links a:hover { text-decoration: underline; }
        </style>
        <script>
            async function updateStats() {
                try {
                    const res = await fetch('/api/dashboard');
                    const data = await res.json();
                    document.getElementById('stats').innerHTML = JSON.stringify(data, null, 2);
                    document.getElementById('updated').innerText = 'Updated: ' + new Date().toLocaleTimeString();
                } catch (e) {
                    console.error('Error:', e);
                }
            }
            setInterval(updateStats, 2000);
            updateStats();
        </script>
    </head>
    <body>
        <div class="container">
            <h1>⚡ SuperMemoriaCore v1.3 Dashboard</h1>
            
            <div class="links">
                <a href="/api/stats">📊 Raw Stats</a>
                <a href="/metrics">📈 Prometheus</a>
                <a href="/docs">📖 API Docs</a>
                <a href="/redoc">📚 ReDoc</a>
            </div>

            <div class="card">
                <h2>Real-time Metrics</h2>
                <div id="updated" style="color: #888; font-size: 12px;"></div>
                <pre id="stats" style="background: #0a0a0a; padding: 10px; border-radius: 4px; overflow-x: auto;"></pre>
            </div>
        </div>
    </body>
    </html>
    """
    return HTMLResponse(html)

# ============================================================================
# Lifespan
# ============================================================================

@app.on_event("startup")
async def startup():
    logger.info("🚀 Dashboard started")
    logger.info(f"  Connecting to gRPC: {GRPC_HOST}:{GRPC_PORT}")

@app.on_event("shutdown")
async def shutdown():
    logger.info("📴 Dashboard shutdown")

# ============================================================================
# Main
# ============================================================================

if __name__ == "__main__":
    logger.info(f"Starting SMC Dashboard on {DASHBOARD_HOST}:{DASHBOARD_PORT}")
    uvicorn.run(
        app,
        host=DASHBOARD_HOST,
        port=DASHBOARD_PORT,
        log_level="info",
    )
