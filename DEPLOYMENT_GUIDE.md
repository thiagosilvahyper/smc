# 🚀 SuperMemoriaCore v1.3 - Deployment Guide

## Quick Start (5 minutos)

```bash
# 1️⃣ Clone + Setup
git clone https://seu-repo/smc-v1.3 .
cd smc-v1.3

# 2️⃣ Configure (copiar template)
cp .env.example .env

# 3️⃣ Gerar gRPC stubs (uma vez)
make proto

# 4️⃣ Deploy one-click
make up

# 5️⃣ Verificar saúde
make health

# 6️⃣ Ver dashboard
open http://localhost:8000
```

**That's it!** 🎉

---

## Detailed Setup

### Prerequisites

- Docker 20.10+
- Docker Compose 2.0+
- 2GB+ RAM disponível
- Linux/macOS/Windows with WSL2

### Step 1: Clone & Configure

```bash
# Clone o repo
git clone https://github.com/seu-nome/SuperMemoriaCore-v1.3.git smc
cd smc

# Copiar configuração
cp .env.example .env

# (Opcional) Customizar
nano .env
# Editar:
#   SMC_DDR_CAPACITY_MB=512 (ajustar conforme RAM)
#   SMC_GRPC_WORKERS=10
#   GRAFANA_ADMIN_PASSWORD=mudar_isso
```

### Step 2: Build Images

```bash
# Build (leva 2-3 minutos, compila LZ4 nativo)
docker-compose build

# Ou use make:
make build
```

### Step 3: Start Services

```bash
# Iniciar tudo
docker-compose up -d

# Ou:
make up

# Verificar status
docker-compose ps
```

**Output esperado**:
```
NAME                  STATUS              PORTS
smc-grpc-server       Up 5 seconds        0.0.0.0:50051->50051/tcp
smc-dashboard         Up 4 seconds        0.0.0.0:8000->8000/tcp
smc-prometheus        Up 3 seconds        0.0.0.0:9090->9090/tcp
smc-grafana           Up 2 seconds        0.0.0.0:3000->3000/tcp
```

### Step 4: Access Services

| Service | URL | Credentials |
|---------|-----|-------------|
| Dashboard | http://localhost:8000 | - |
| Prometheus | http://localhost:9090 | - |
| Grafana | http://localhost:3000 | admin / changeme |
| gRPC API | localhost:50051 | - |

---

## Testing

### 4.1 Health Check

```bash
# Health endpoint
curl http://localhost:8000/health
# Resposta: {"status":"healthy","grpc_connected":true}
```

### 4.2 Get Metrics

```bash
# JSON metrics
curl http://localhost:8000/api/stats | jq .

# Prometheus format
curl http://localhost:9090/api/v1/query?query=smc_ddr_used_bytes
```

### 4.3 Test gRPC (using grpcurl)

```bash
# Install grpcurl (se não tiver)
# macOS: brew install grpcurl
# Linux: https://github.com/fullstorydev/grpcurl/releases

# List services
grpcurl -plaintext localhost:50051 list
# Resposta:
# grpc.health.v1.Health
# supermemoriacore.SuperMemoriaCoreService

# Test CreateBlock
grpcurl -plaintext \
  -d '{"file_id":1,"offset":0,"data":"aGVsbG8gd29ybGQ="}' \
  localhost:50051 supermemoriacore.SuperMemoriaCoreService/CreateBlock

# Test AccessBlock
grpcurl -plaintext \
  -d '{"file_id":1,"offset":0}' \
  localhost:50051 supermemoriacore.SuperMemoriaCoreService/AccessBlock

# Stream metrics
grpcurl -plaintext \
  localhost:50051 supermemoriacore.SuperMemoriaCoreService/StreamMetrics
```

### 4.4 Load Testing (opcional)

```bash
# Usar Python gRPC client
python tests/load_test.py --requests 10000 --concurrency 10
```

---

## Production Deployment

### Kubernetes (Cloud)

```bash
# 1. Build e push para registry
make push  # Requer DOCKER_REGISTRY env var

# 2. Deploy em K8s
make k8s-deploy

# 3. Verificar
kubectl get pods -n smc
kubectl logs -f deployment/smc-grpc -n smc
```

**Exemplo k8s/deployment.yml**:
```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: smc-grpc
  namespace: smc
spec:
  replicas: 3
  selector:
    matchLabels:
      app: smc-grpc
  template:
    metadata:
      labels:
        app: smc-grpc
    spec:
      containers:
      - name: grpc
        image: your-registry/smc:v1.3-grpc
        ports:
        - containerPort: 50051
          name: grpc
        resources:
          requests:
            cpu: 1.0
            memory: 1Gi
          limits:
            cpu: 2.0
            memory: 2Gi
        livenessProbe:
          exec:
            command: ["python", "-c", "import grpc; print('OK')"]
          initialDelaySeconds: 10
          periodSeconds: 10
---
apiVersion: v1
kind: Service
metadata:
  name: smc-grpc
  namespace: smc
spec:
  type: LoadBalancer
  ports:
  - port: 50051
    targetPort: grpc
  selector:
    app: smc-grpc
```

### Docker Swarm

```bash
# Deploy stack
docker stack deploy -c docker-compose.yml smc

# Verificar
docker service ls
docker service logs smc_smc-grpc
```

### Bare Metal / VM

```bash
# 1. Install dependencies
sudo apt-get update
sudo apt-get install -y python3.11 python3-pip docker.io docker-compose

# 2. Add user to docker group
sudo usermod -aG docker $USER
newgrp docker

# 3. Clone + deploy
git clone ... && cd smc
docker-compose up -d

# 4. Monitor
docker-compose logs -f
```

---

## Performance Tuning

### Memory Configuration

```bash
# Aumentar DDR capacity (se tiver RAM disponível)
# .env:
SMC_DDR_CAPACITY_MB=1024    # 1GB instead of 512MB
SMC_HOT_FRACTION=0.40       # Mais espaço para HOT
SMC_WARM_FRACTION=0.35

# Restart
docker-compose restart smc-grpc
```

### gRPC Workers

```bash
# Para workloads com alta concorrência:
SMC_GRPC_WORKERS=20         # Default: 10

docker-compose restart smc-grpc
```

### LZ4 Compression Level

**Editar smc_grpc_service.py**:
```python
self.comp = Compressor(level=1, use_lz4=True)  # 1 = speed, 9 = compression
# Para mais compressão: level=6
```

---

## Monitoring & Observability

### Prometheus Queries

```promql
# Memory usage over time
rate(smc_ddr_used_bytes[1m])

# Access latency percentiles
histogram_quantile(0.99, rate(smc_latency_us_bucket[5m]))

# Cache hit rate (estimado)
(smc_hot_blocks + smc_warm_blocks) / (smc_hot_blocks + smc_warm_blocks + smc_cold_blocks)

# Error rate
rate(smc_grpc_errors_total[5m])
```

### Grafana Dashboards

1. Abrir http://localhost:3000
2. Login: admin / changeme
3. Configure data source: http://prometheus:9090
4. Import dashboard (ID: 1860 ou create custom)

### Log Aggregation

```bash
# Ver logs em tempo real
docker-compose logs -f smc-grpc

# Salvar em arquivo
docker-compose logs smc-grpc > smc-grpc.log

# Logs estruturados em JSON
cat /var/log/smc/grpc_server.log | jq .
```

---

## Troubleshooting

### gRPC Server não inicia

```bash
# Verificar logs
docker-compose logs smc-grpc

# Erro comum: Port 50051 em uso
lsof -i :50051
kill -9 <PID>

# Ou usar porta diferente
SMC_GRPC_PORT=50052 docker-compose up -d
```

### Dashboard não conecta ao gRPC

```bash
# Verificar conectividade entre containers
docker-compose exec smc-dashboard \
  python -c "import grpc; print(grpc.__version__)"

# Testar gRPC do container
docker-compose exec smc-dashboard \
  grpcurl -plaintext smc-grpc:50051 list
```

### Out of Memory

```bash
# Aumentar DDR capacity em .env
SMC_DDR_CAPACITY_MB=256   # Reduzir de 512

# Aumentar swap (Linux)
fallocate -l 4G /swapfile
chmod 600 /swapfile
mkswap /swapfile
swapon /swapfile
```

### High Latency

```bash
# 1. Verificar CPU
docker stats

# 2. Aumentar workers
SMC_GRPC_WORKERS=20

# 3. Verificar rede
ping localhost
netstat -an | grep 50051
```

---

## Backup & Recovery

### Data Backup

```bash
# Backup COLD tier data
docker cp smc-grpc-server:/var/smc/offload ./backup-offload

# Backup Prometheus data
docker cp smc-prometheus:/prometheus ./backup-prometheus

# Backup Grafana dashboards
docker cp smc-grafana:/var/lib/grafana ./backup-grafana
```

### Restore

```bash
# Restore COLD tier
docker cp ./backup-offload smc-grpc-server:/var/smc/offload

# Restart services
docker-compose restart smc-grpc
```

---

## Cleanup

```bash
# Parar containers (preservar dados)
docker-compose stop

# Remover containers + dados
docker-compose down -v

# Limpeza completa
docker-compose down -v
docker rmi smc-grpc-server smc-dashboard
rm -rf smc-prometheus-data smc-grafana-data
```

---

## Performance Baseline

```bash
# Após deploy, executar benchmark
docker exec smc-grpc-server python -c "from supermemoria_core import *; ..."

# Ou via cliente Python
python tests/bench_client.py

# Output esperado:
# HOT access:  5-10 µs   (100k+ ops/sec)
# WARM access: 200 µs    (5k+ ops/sec)  
# Create:      50 µs     (20k+ ops/sec)
```

---

## Next Steps

1. ✅ Deploy v1.3 (agora)
2. 📊 Monitor métricas por 1 semana
3. 🔧 Ajustar configuração baseado em dados reais
4. 🚀 Planejar upgrade para v2.0 (Rust)
5. 💰 Monetizar / Vender acesso

---

## Support

**Issues**:
- GitHub: https://github.com/seu-repo/smc/issues

**Documentation**:
- API Docs: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc

**Contact**:
- Email: support@smc.io
- Slack: [invite link]

---

*SuperMemoriaCore v1.3 Deployment Guide*
*Last updated: Janeiro 2026*
