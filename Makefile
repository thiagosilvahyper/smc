.PHONY: help setup build up down logs clean proto test bench docs push

# ============================================================================
# SuperMemoriaCore v1.3 - Makefile
# ============================================================================

SHELL := /bin/bash
.DEFAULT_GOAL := help

# Colors
BLUE := \033[0;34m
GREEN := \033[0;32m
RED := \033[0;31m
YELLOW := \033[0;33m
NC := \033[0m

help: ## Mostrar esta mensagem de ajuda
	@echo -e "$(BLUE)SuperMemoriaCore v1.3 - Makefile$(NC)"
	@echo ""
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "$(BLUE)%-20s$(NC) %s\n", $$1, $$2}'

# ============================================================================
# Setup & Installation
# ============================================================================

setup: ## Setup inicial: criar .env, instalar dependências locais
	@echo -e "$(YELLOW)Setting up SuperMemoriaCore...$(NC)"
	@[ -f .env ] || cp .env.example .env
	@echo -e "$(GREEN)✓ .env created$(NC)"
	@pip install --upgrade pip setuptools wheel
	@pip install -r requirements.txt
	@echo -e "$(GREEN)✓ Dependencies installed$(NC)"

# ============================================================================
# Protocol Buffers
# ============================================================================

proto: ## Gerar stubs gRPC a partir de smc.proto
	@echo -e "$(YELLOW)Generating gRPC stubs from smc.proto...$(NC)"
	@python -m grpc_tools.protoc \
		-I. \
		--python_out=. \
		--grpc_python_out=. \
		--mypy_out=. \
		smc.proto
	@echo -e "$(GREEN)✓ gRPC stubs generated (smc_pb2.py, smc_pb2_grpc.py)$(NC)"

# ============================================================================
# Docker Build & Run
# ============================================================================

build: ## Build Docker images
	@echo -e "$(YELLOW)Building Docker images...$(NC)"
	@docker-compose build --no-cache
	@echo -e "$(GREEN)✓ Images built$(NC)"

up: ## Iniciar containers (build + start)
	@echo -e "$(YELLOW)Starting services...$(NC)"
	@docker-compose up -d --build
	@echo -e "$(GREEN)✓ Services started$(NC)"
	@echo -e "  - gRPC server: localhost:50051"
	@echo -e "  - Dashboard:   http://localhost:8000"
	@echo -e "  - Prometheus:  http://localhost:9090"
	@echo -e "  - Grafana:     http://localhost:3000 (admin/changeme)"

down: ## Parar containers
	@echo -e "$(YELLOW)Stopping services...$(NC)"
	@docker-compose down
	@echo -e "$(GREEN)✓ Services stopped$(NC)"

restart: ## Restart containers
	@echo -e "$(YELLOW)Restarting services...$(NC)"
	@docker-compose restart
	@echo -e "$(GREEN)✓ Services restarted$(NC)"

status: ## Ver status dos containers
	@docker-compose ps

logs: ## Ver logs em tempo real
	@docker-compose logs -f

logs-smc: ## Ver logs do gRPC server
	@docker-compose logs -f smc-grpc

logs-dashboard: ## Ver logs do dashboard
	@docker-compose logs -f smc-dashboard

# ============================================================================
# Testing
# ============================================================================

test: ## Executar testes unitários
	@echo -e "$(YELLOW)Running tests...$(NC)"
	@pytest tests/ -v --tb=short
	@echo -e "$(GREEN)✓ Tests completed$(NC)"

bench: ## Executar benchmark de performance
	@echo -e "$(YELLOW)Running benchmark...$(NC)"
	@python benchmarks/bench_smc.py
	@echo -e "$(GREEN)✓ Benchmark completed$(NC)"

# ============================================================================
# Health Checks
# ============================================================================

health: ## Verificar saúde dos serviços
	@echo -e "$(BLUE)Health Checks:$(NC)"
	@echo -n "  gRPC:      "
	@curl -s http://localhost:50051/v1/status >/dev/null && echo -e "$(GREEN)✓$(NC)" || echo -e "$(RED)✗$(NC)"
	@echo -n "  Dashboard: "
	@curl -s http://localhost:8000/health | jq -r '.status' 2>/dev/null && echo -e "$(GREEN)✓$(NC)" || echo -e "$(RED)✗$(NC)"
	@echo -n "  Prometheus:"
	@curl -s http://localhost:9090/-/healthy >/dev/null && echo -e "$(GREEN)✓$(NC)" || echo -e "$(RED)✗$(NC)"

metrics: ## Obter métricas atuais
	@curl -s http://localhost:8000/api/stats | jq '.'

# ============================================================================
# Code Quality
# ============================================================================

format: ## Format código com Black
	@echo -e "$(YELLOW)Formatting code...$(NC)"
	@black supermemoria_core.py smc_grpc_service.py smc_dashboard.py
	@echo -e "$(GREEN)✓ Code formatted$(NC)"

lint: ## Lint código com Pylint
	@echo -e "$(YELLOW)Linting code...$(NC)"
	@pylint supermemoria_core.py smc_grpc_service.py smc_dashboard.py --disable=all --enable=E,F
	@echo -e "$(GREEN)✓ Linting completed$(NC)"

typecheck: ## Type checking com mypy
	@echo -e "$(YELLOW)Type checking...$(NC)"
	@mypy supermemoria_core.py smc_grpc_service.py smc_dashboard.py --ignore-missing-imports
	@echo -e "$(GREEN)✓ Type checking completed$(NC)"

# ============================================================================
# Deployment
# ============================================================================

push: ## Push images para registry
	@echo -e "$(YELLOW)Pushing images...$(NC)"
	@docker tag smc-grpc-server:latest your-registry/smc:v1.3-grpc
	@docker tag smc-dashboard:latest your-registry/smc:v1.3-dashboard
	@docker push your-registry/smc:v1.3-grpc
	@docker push your-registry/smc:v1.3-dashboard
	@echo -e "$(GREEN)✓ Images pushed$(NC)"

k8s-deploy: ## Deploy em Kubernetes (requer k8s config)
	@echo -e "$(YELLOW)Deploying to Kubernetes...$(NC)"
	@kubectl apply -f k8s/namespace.yml
	@kubectl apply -f k8s/configmap.yml
	@kubectl apply -f k8s/deployment.yml
	@kubectl apply -f k8s/service.yml
	@echo -e "$(GREEN)✓ Deployed to Kubernetes$(NC)"

# ============================================================================
# Cleanup
# ============================================================================

clean: ## Remove containers, volumes e dados temporários
	@echo -e "$(YELLOW)Cleaning up...$(NC)"
	@docker-compose down -v
	@find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	@find . -type f -name "*.pyc" -delete
	@echo -e "$(GREEN)✓ Cleanup completed$(NC)"

clean-all: clean ## Remove tudo + imagens Docker
	@echo -e "$(YELLOW)Removing Docker images...$(NC)"
	@docker rmi smc-grpc-server smc-dashboard smc_smc-grpc smc_smc-dashboard 2>/dev/null || true
	@echo -e "$(GREEN)✓ All cleaned$(NC)"

# ============================================================================
# Documentation
# ============================================================================

docs: ## Generate API documentation
	@echo -e "$(YELLOW)Generating documentation...$(NC)"
	@curl -s http://localhost:8000/docs > docs/swagger.html
	@echo -e "$(GREEN)✓ Documentation generated$(NC)"

# ============================================================================
# Development
# ============================================================================

dev: ## Modo desenvolvimento (sem Docker)
	@echo -e "$(YELLOW)Starting in development mode...$(NC)"
	@echo -e "  1. Terminal 1: python smc_grpc_service.py"
	@echo -e "  2. Terminal 2: python smc_dashboard.py"

install-dev: ## Instalar dev dependencies
	@pip install pytest pytest-asyncio black pylint mypy

# ============================================================================
# Info
# ============================================================================

info: ## Mostrar informações do projeto
	@echo -e "$(BLUE)SuperMemoriaCore v1.3$(NC)"
	@echo ""
	@echo -e "$(YELLOW)Arquitectura:$(NC)"
	@echo "  Core:      EdgeCore v6.3 + Debt-weighted LRU"
	@echo "  Compression: LZ4 fast-path + Zlib fallback"
	@echo "  Tiering:   HOT (uncompressed) / WARM (LZ4) / COLD (persistent)"
	@echo "  API:       gRPC + HTTP/2 + FastAPI Dashboard"
	@echo ""
	@echo -e "$(YELLOW)Performance Target:$(NC)"
	@echo "  HOT access:     1-5 µs  (1M+ ops/sec)"
	@echo "  WARM access:    100-500 µs (100k+ ops/sec)"
	@echo "  COLD access:    1-10 ms (1-10k ops/sec)"
	@echo ""
	@echo -e "$(YELLOW)Memory:$(NC)"
	@echo "  DDR Capacity:   512MB (configurable)"
	@echo "  HOT:            30% (~154MB uncompressed)"
	@echo "  WARM:           40% (~205MB compressed)"
	@echo "  COLD:           Persistent storage (S3/disk)"
	@echo ""
	@echo -e "$(YELLOW)Monitoring:$(NC)"
	@echo "  Prometheus:     http://localhost:9090"
	@echo "  Grafana:        http://localhost:3000"
	@echo "  Dashboard:      http://localhost:8000"
	@echo ""
	@echo -e "$(YELLOW)gRPC API:$(NC)"
	@echo "  Host: localhost:50051"
	@echo "  Use tools: grpcurl, BloomRPC, ou Python gRPC clients"
