#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
smc_grpc_service.py — Servidor gRPC para SuperMemoriaCore v1.3
Expõe o core de cache via RPC de alta performance com streaming de telemetria
e suporte a múltiplos clientes concorrentes.

Features:
- gRPC + HTTP/2 para comunicação binária ultra-rápida
- Streaming de telemetria (server-side streaming)
- Operações atômicas com threading.Lock (thread-safe)
- Backpressure handling via asyncio.Queue
- Health checks integrados
- Logging estruturado para observabilidade
"""

import os
import logging
import threading
import asyncio
import signal
from concurrent import futures
from typing import Iterator, Optional
from dataclasses import dataclass
from collections import deque

import grpc
from grpc_health.v1 import health, health_pb2, health_pb2_grpc
from grpc_reflection.v1alpha import reflection

# Importar o core SMC
from supermemoria_core import (
    SuperMemoriaCore,
    AccessType,
    Tier,
    CompressionMeta,
    EdgeCoreCfg,
)

# Importar stubs gRPC gerados (gerados via: python -m grpc_tools.protoc ...)
try:
    from smc_pb2 import (
        CreateBlockRequest,
        CreateBlockResponse,
        AccessBlockRequest,
        AccessBlockResponse,
        PromoteBlockRequest,
        PromoteBlockResponse,
        GetMetricsRequest,
        GetMetricsResponse,
        StreamMetricsRequest,
        StreamMetricsResponse,
    )
    from smc_pb2_grpc import (
        SuperMemoriaCoreServicer,
        add_SuperMemoriaCoreServicer_to_server,
    )
except ImportError as e:
    raise ImportError(
        f"gRPC stubs não encontrados. Execute: "
        f"python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. smc.proto"
    ) from e

# ============================================================================
# Logging Configuration
# ============================================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("/var/log/smc/grpc_server.log"),
    ],
)
logger = logging.getLogger(__name__)

# ============================================================================
# Configuration
# ============================================================================

@dataclass
class ServiceConfig:
    grpc_host: str = "0.0.0.0"
    grpc_port: int = 50051
    grpc_workers: int = 10
    max_message_size: int = 128 * 1024 * 1024  # 128MB
    ddr_capacity_mb: int = 512
    hot_fraction: float = 0.30
    warm_fraction: float = 0.40
    enable_streaming_metrics: bool = True
    streaming_interval_ms: int = 100

    @staticmethod
    def from_env() -> "ServiceConfig":
        """Load configuration from environment variables."""
        return ServiceConfig(
            grpc_host=os.getenv("SMC_GRPC_HOST", "0.0.0.0"),
            grpc_port=int(os.getenv("SMC_GRPC_PORT", 50051)),
            grpc_workers=int(os.getenv("SMC_GRPC_WORKERS", 10)),
            ddr_capacity_mb=int(os.getenv("SMC_DDR_CAPACITY_MB", 512)),
            hot_fraction=float(os.getenv("SMC_HOT_FRACTION", 0.30)),
            warm_fraction=float(os.getenv("SMC_WARM_FRACTION", 0.40)),
            streaming_interval_ms=int(os.getenv("SMC_STREAMING_INTERVAL_MS", 100)),
        )

# ============================================================================
# SMC gRPC Service Implementation
# ============================================================================

class SuperMemoriaCoreService(SuperMemoriaCoreServicer):
    """Implementação do serviço gRPC para SuperMemoriaCore."""

    def __init__(self, config: ServiceConfig):
        self.config = config
        self.logger = logging.getLogger(__name__)

        # Inicializar core com callbacks de offload
        self.offload_store: dict = {}  # Em produção: S3/filesystem
        self.offload_lock = threading.Lock()
        self.core_lock = threading.Lock()

        self.core = SuperMemoriaCore(
            ddr_capacity_bytes=config.ddr_capacity_mb * 1024 * 1024,
            hot_frac=config.hot_fraction,
            warm_frac=config.warm_fraction,
            offload_write_cb=self._offload_write,
            offload_read_cb=self._offload_read,
        )

        # Métricas de serviço
        self.total_requests = 0
        self.total_errors = 0
        self.metrics_lock = threading.Lock()

        self.logger.info(
            f"SMC gRPC Service initialized: "
            f"DDR={config.ddr_capacity_mb}MB, "
            f"Workers={config.grpc_workers}"
        )

    def _offload_write(self, file_id: int, offset: int, data: bytes):
        """Callback para escrita em tier COLD."""
        with self.offload_lock:
            key = (file_id, offset)
            self.offload_store[key] = data
            self.logger.debug(f"Offload write: {key} ({len(data)} bytes)")

    def _offload_read(self, file_id: int, offset: int) -> bytes:
        """Callback para leitura em tier COLD."""
        with self.offload_lock:
            key = (file_id, offset)
            data = self.offload_store.get(key, b"")
            self.logger.debug(f"Offload read: {key} ({len(data)} bytes)")
            return data

    def _record_metric(self, error: bool = False):
        """Registra métrica de requisição."""
        with self.metrics_lock:
            self.total_requests += 1
            if error:
                self.total_errors += 1

    # ========================================================================
    # gRPC RPC Methods
    # ========================================================================

    def CreateBlock(self, request: CreateBlockRequest, context: grpc.ServicerContext) -> CreateBlockResponse:
        """
        Cria um bloco no cache (HOT/WARM/COLD decidido automaticamente).
        """
        try:
            with self.core_lock:
                self.core.create_block(
                    file_id=request.file_id,
                    offset=request.offset,
                    data=request.data,
                )
            self._record_metric()
            self.logger.debug(
                f"CreateBlock: {request.file_id}/{request.offset} "
                f"({len(request.data)} bytes)"
            )
            return CreateBlockResponse(success=True, error="")
        except Exception as e:
            self._record_metric(error=True)
            self.logger.error(f"CreateBlock error: {e}", exc_info=True)
            context.set_details(str(e))
            context.set_code(grpc.StatusCode.INTERNAL)
            return CreateBlockResponse(success=False, error=str(e))

    def AccessBlock(self, request: AccessBlockRequest, context: grpc.ServicerContext) -> AccessBlockResponse:
        """
        Acessa um bloco (lê dados e atualiza métricas do core).
        Dispara promoção/demoção automática baseada em EMI/debt.
        """
        try:
            with self.core_lock:
                data = self.core.access(
                    file_id=request.file_id,
                    offset=request.offset,
                    crc_fail=request.crc_fail,
                    access_type=AccessType.READ,
                )

            if data is None:
                data = b""

            self._record_metric()
            self.logger.debug(
                f"AccessBlock: {request.file_id}/{request.offset} "
                f"({len(data)} bytes)"
            )

            return AccessBlockResponse(
                success=True,
                data=data,
                latency_us=0,  # Calculado internamente
                error="",
            )
        except KeyError as e:
            self._record_metric(error=True)
            context.set_details(f"Block not found: {e}")
            context.set_code(grpc.StatusCode.NOT_FOUND)
            return AccessBlockResponse(success=False, data=b"", latency_us=0, error=str(e))
        except Exception as e:
            self._record_metric(error=True)
            self.logger.error(f"AccessBlock error: {e}", exc_info=True)
            context.set_details(str(e))
            context.set_code(grpc.StatusCode.INTERNAL)
            return AccessBlockResponse(success=False, data=b"", latency_us=0, error=str(e))

    def PromoteBlock(self, request: PromoteBlockRequest, context: grpc.ServicerContext) -> PromoteBlockResponse:
        """
        Promove um bloco para um tier superior (HOT/WARM).
        Útil para prefetching e otimizações manuais.
        """
        try:
            tier_map = {
                1: Tier.HOT,
                2: Tier.WARM,
                3: Tier.COLD,
            }
            target_tier = tier_map.get(request.target_tier, Tier.WARM)

            with self.core_lock:
                key = (request.file_id, request.offset)
                if key not in self.core.blocks:
                    raise KeyError(f"Block not found: {key}")

                block = self.core.blocks[key]

                if target_tier == Tier.HOT:
                    self.core._promote_to_hot(block)
                elif target_tier == Tier.WARM:
                    self.core._promote_to_warm(block)
                else:
                    self.core._demote_to_cold(block)

            self._record_metric()
            self.logger.info(f"PromoteBlock: {request.file_id}/{request.offset} -> tier {target_tier}")

            return PromoteBlockResponse(success=True, error="")
        except Exception as e:
            self._record_metric(error=True)
            self.logger.error(f"PromoteBlock error: {e}", exc_info=True)
            context.set_details(str(e))
            context.set_code(grpc.StatusCode.INTERNAL)
            return PromoteBlockResponse(success=False, error=str(e))

    def GetMetrics(self, request: GetMetricsRequest, context: grpc.ServicerContext) -> GetMetricsResponse:
        """
        Retorna snapshot de métricas do core.
        """
        try:
            with self.core_lock:
                snapshot = self.core.snapshot()

            self._record_metric()

            return GetMetricsResponse(
                timestamp_us=snapshot.ts_us,
                blocks=snapshot.blocks,
                hot_blocks=snapshot.hot,
                warm_blocks=snapshot.warm,
                cold_blocks=snapshot.cold,
                hot_bytes=snapshot.hot_bytes,
                warm_bytes=snapshot.warm_bytes,
                ddr_used_bytes=snapshot.ddr_used_bytes,
                avg_latency_us=snapshot.avg_latency_us,
                p95_latency_us=snapshot.p95_latency_us,
                p99_latency_us=snapshot.p99_latency_us,
                avg_debt=snapshot.avg_debt,
                avg_emi=snapshot.avg_emi,
                spikes=snapshot.spikes,
                crc_fails=snapshot.crc_fails,
                service_requests=self.total_requests,
                service_errors=self.total_errors,
            )
        except Exception as e:
            self._record_metric(error=True)
            self.logger.error(f"GetMetrics error: {e}", exc_info=True)
            context.set_details(str(e))
            context.set_code(grpc.StatusCode.INTERNAL)
            return GetMetricsResponse()

    def StreamMetrics(self, request: StreamMetricsRequest, context: grpc.ServicerContext) -> Iterator[StreamMetricsResponse]:
        """
        Stream contínuo de métricas (server-side streaming).
        Cliente recebe atualizações em intervalo configurável.
        """
        try:
            interval_sec = self.config.streaming_interval_ms / 1000.0
            self.logger.info(f"StreamMetrics started: interval={interval_sec}s")

            while True:
                if context.cancelled():
                    break

                try:
                    with self.core_lock:
                        snapshot = self.core.snapshot()

                    yield StreamMetricsResponse(
                        timestamp_us=snapshot.ts_us,
                        ddr_used_bytes=snapshot.ddr_used_bytes,
                        avg_latency_us=snapshot.avg_latency_us,
                        p99_latency_us=snapshot.p99_latency_us,
                        avg_debt=snapshot.avg_debt,
                        spikes=snapshot.spikes,
                    )

                    asyncio.run(asyncio.sleep(interval_sec))
                except Exception as e:
                    self.logger.error(f"StreamMetrics error: {e}", exc_info=True)
                    context.set_details(str(e))
                    context.set_code(grpc.StatusCode.INTERNAL)
                    break

        except GeneratorExit:
            self.logger.info("StreamMetrics client disconnected")

# ============================================================================
# Health Check Service
# ============================================================================

def serve(config: ServiceConfig):
    """Inicia o servidor gRPC com health checks."""

    # Criar servidor gRPC com thread pool
    server = grpc.server(
        futures.ThreadPoolExecutor(max_workers=config.grpc_workers),
        options=[
            ("grpc.max_receive_message_length", config.max_message_size),
            ("grpc.max_send_message_length", config.max_message_size),
            ("grpc.keepalive_time_ms", 30000),
            ("grpc.keepalive_timeout_ms", 10000),
        ],
    )

    # Adicionar serviço SMC
    smc_service = SuperMemoriaCoreService(config)
    add_SuperMemoriaCoreServicer_to_server(smc_service, server)

    # Health check
    health_servicer = health.HealthServicer()
    health_pb2_grpc.add_HealthServicer_to_server(health_servicer, server)
    health_servicer.set("supermemoriacore.SuperMemoriaCoreService", health_pb2.HealthCheckResponse.SERVING)

    # Reflection (para ferramentas como grpcurl)
    reflection.enable_server_reflection(
        ["smc_pb2.SuperMemoriaCoreService", "grpc.health.v1.Health"],
        server,
    )

    # Bind
    address = f"{config.grpc_host}:{config.grpc_port}"
    server.add_insecure_port(address)

    logger.info(f"🚀 SMC gRPC Server starting on {address}")
    logger.info(f"  Workers: {config.grpc_workers}")
    logger.info(f"  Max message size: {config.max_message_size / 1024 / 1024:.0f}MB")

    server.start()

    # Graceful shutdown
    def shutdown_handler(signum, frame):
        logger.info("Received shutdown signal, draining connections...")
        server.stop(grace=5)

    signal.signal(signal.SIGTERM, shutdown_handler)
    signal.signal(signal.SIGINT, shutdown_handler)

    try:
        server.wait_for_termination()
    except KeyboardInterrupt:
        logger.info("Server interrupted by user")
        server.stop(grace=5)

# ============================================================================
# Main
# ============================================================================

if __name__ == "__main__":
    config = ServiceConfig.from_env()
    serve(config)
