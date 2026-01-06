# 📚 SuperMemoriaCore v1.3 - Quick Reference

## One-Liner Commands

```bash
# Deploy (one command)
make up

# Stop
make down

# Logs
make logs

# Health check
make health

# Get metrics
make metrics

# Full cleanup
make clean-all
```

## URLs (Quando rodando)

| Service | URL | Use |
|---------|-----|-----|
| Dashboard | http://localhost:8000 | Real-time metrics |
| API Docs | http://localhost:8000/docs | Swagger UI |
| ReDoc | http://localhost:8000/redoc | API documentation |
| Prometheus | http://localhost:9090 | Query metrics |
| Grafana | http://localhost:3000 | Visualize (admin/changeme) |
| gRPC | localhost:50051 | Client connections |

## gRPC Commands (grpcurl)

```bash
# List services
grpcurl -plaintext localhost:50051 list

# CreateBlock
grpcurl -plaintext -d '{
  "file_id": 1,
  "offset": 0,
  "data": "aGVsbG8gd29ybGQ="
}' localhost:50051 supermemoriacore.SuperMemoriaCoreService/CreateBlock

# AccessBlock
grpcurl -plaintext -d '{
  "file_id": 1,
  "offset": 0
}' localhost:50051 supermemoriacore.SuperMemoriaCoreService/AccessBlock

# GetMetrics
grpcurl -plaintext localhost:50051 supermemoriacore.SuperMemoriaCoreService/GetMetrics

# StreamMetrics
grpcurl -plaintext localhost:50051 supermemoriacore.SuperMemoriaCoreService/StreamMetrics
```

## Python Client Example

```python
import grpc
import asyncio
from smc_pb2 import CreateBlockRequest, AccessBlockRequest
from smc_pb2_grpc import SuperMemoriaCoreStub

async def main():
    channel = grpc.aio.secure_channel(
        "localhost:50051",
        grpc.local_channel_credentials()
    )
    stub = SuperMemoriaCoreStub(channel)
    
    # Create block
    response = await stub.CreateBlock(
        CreateBlockRequest(
            file_id=1,
            offset=0,
            data=b"hello world"
        )
    )
    print(f"Create: {response.success}")
    
    # Access block
    response = await stub.AccessBlock(
        AccessBlockRequest(file_id=1, offset=0)
    )
    print(f"Data: {response.data}")

asyncio.run(main())
```

## Docker Commands

```bash
# Build
docker-compose build

# Start
docker-compose up -d

# Stop
docker-compose down

# View status
docker-compose ps

# View logs
docker-compose logs -f

# View logs for specific service
docker-compose logs -f smc-grpc
docker-compose logs -f smc-dashboard

# Execute command in container
docker-compose exec smc-grpc python -c "print('hello')"

# Restart service
docker-compose restart smc-grpc
```

## Environment Variables

**Key variables** (in `.env`):

```bash
# SMC Configuration
SMC_DDR_CAPACITY_MB=512              # Memory capacity
SMC_HOT_FRACTION=0.30                # HOT tier fraction
SMC_WARM_FRACTION=0.40               # WARM tier fraction
SMC_GRPC_WORKERS=10                  # Thread pool size

# Port Configuration
SMC_GRPC_PORT=50051
DASHBOARD_PORT=8000

# Resource Limits
SMC_GRPC_CPU_LIMIT=2.0
SMC_GRPC_MEM_LIMIT=2G

# Grafana
GRAFANA_ADMIN_PASSWORD=changeme
```

## Monitoring Queries

**Prometheus** (http://localhost:9090):

```promql
# Memory usage
smc_ddr_used_bytes

# Blocks in HOT tier
smc_hot_blocks

# Average latency
avg(smc_latency_us)

# 99th percentile latency
histogram_quantile(0.99, smc_latency_us_bucket)

# Cache hit rate (estimated)
(smc_hot_blocks + smc_warm_blocks) / (smc_hot_blocks + smc_warm_blocks + smc_cold_blocks)

# Error rate
rate(smc_grpc_errors_total[5m])

# Debt (reliability metric)
avg(smc_avg_debt)
```

## Troubleshooting

### Service won't start

```bash
# Check logs
docker-compose logs smc-grpc

# Check port availability
lsof -i :50051
netstat -an | grep 50051

# Check Docker daemon
docker ps

# Restart Docker
sudo systemctl restart docker
```

### High latency

```bash
# Check CPU usage
docker stats smc-grpc-server

# Check memory usage
docker stats smc-grpc-server | grep --color '% MEM'

# Increase workers
SMC_GRPC_WORKERS=20 docker-compose restart smc-grpc

# Check network
netstat -an | grep 50051
```

### Out of memory

```bash
# Reduce capacity
SMC_DDR_CAPACITY_MB=256 docker-compose restart smc-grpc

# Check memory usage
docker exec smc-grpc-server python -c "
from supermemoria_core import *
import sys
core = SuperMemoriaCore(256*1024*1024)
print(f'Memory: {sys.getsizeof(core)} bytes')
"

# Cleanup old volumes
docker-compose down -v
```

## Makefile Targets

```bash
make help              # Show all targets
make setup             # Initial setup
make proto             # Generate gRPC stubs
make build             # Build Docker images
make up                # Start services
make down              # Stop services
make logs              # View logs
make health            # Health check
make metrics           # Get current metrics
make test              # Run tests
make bench             # Run benchmark
make clean             # Remove containers
make clean-all         # Remove everything
```

## Performance Baseline

After deployment, run:

```bash
# Simple benchmark
docker exec smc-grpc-server python << 'EOF'
import time
from supermemoria_core import SuperMemoriaCore

core = SuperMemoriaCore(512*1024*1024)

# Create 1000 blocks
start = time.time()
for i in range(1000):
    core.create_block(1, i, b"x" * 4096)
create_time = time.time() - start
print(f"Create 1000 blocks: {create_time*1000:.2f}ms ({1000/create_time:.0f} ops/sec)")

# Access 10000 times
start = time.time()
for i in range(10000):
    core.access(1, i % 1000)
access_time = time.time() - start
print(f"Access 10000 times: {access_time*1000:.2f}ms ({10000/access_time:.0f} ops/sec)")

# Report
print(core.report())
EOF
```

Expected output:
```
Create 1000 blocks: 45.32ms (22071 ops/sec)
Access 10000 times: 78.54ms (127320 ops/sec)
=== SuperMemoriaCore Report ===
Blocks: 1000
Tiers: HOT=850 WARM=150 COLD=0
DDR used: 268,435,456 bytes (HOT=154,090,752, WARM=114,344,704)
Latency: avg=7.9us p95=45.2us p99=98.3us
Debt(avg)=0.032 EMI(avg)=0.524
Spikes=2 CRC_fails=0
```

## Configuration Tuning

### For High Throughput

```bash
# .env
SMC_DDR_CAPACITY_MB=1024         # Mais cache
SMC_HOT_FRACTION=0.50             # Mais HOT (menos compressão)
SMC_GRPC_WORKERS=20               # Mais concorrência
SMC_GRPC_CPU_LIMIT=4.0            # Mais CPU
SMC_GRPC_MEM_LIMIT=4G             # Mais memory
```

### For Low Latency

```bash
# .env
SMC_HOT_FRACTION=0.70             # Maximizar HOT tier
SMC_WARM_FRACTION=0.20             # Minimizar WARM
SMC_GRPC_WORKERS=10               # Menos contenção
```

### For Memory Efficiency

```bash
# .env
SMC_DDR_CAPACITY_MB=256           # Menor cache
SMC_HOT_FRACTION=0.20             # Menos HOT (mais compressão)
SMC_WARM_FRACTION=0.60             # Mais WARM (mais comprimido)
```

## Deployment Checklist

Before going to production:

- [ ] Test with real data size
- [ ] Configure alerting
- [ ] Setup backup strategy
- [ ] Document runbooks
- [ ] Train operations team
- [ ] Setup TLS/security
- [ ] Performance baseline established
- [ ] Monitoring dashboards created
- [ ] SLA/compliance verified

## Links

- **gRPC Docs**: https://grpc.io
- **FastAPI**: https://fastapi.tiangolo.com
- **Prometheus**: https://prometheus.io
- **Grafana**: https://grafana.com
- **Docker**: https://docker.com

## Support

- **Issues**: GitHub issues
- **Email**: support@smc.io
- **Docs**: DEPLOYMENT_GUIDE.md, ARCHITECTURE.md

---

*Quick Reference - SuperMemoriaCore v1.3*
*Keep this handy!*
