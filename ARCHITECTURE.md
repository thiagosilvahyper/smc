# 🏗️ SuperMemoriaCore v1.3 - Architecture & Design

## System Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                         Client Layer                            │
│  Python Client │ Go Client │ Java Client │ gRPC Generic Client │
└────────────────────────────┬────────────────────────────────────┘
                             │ gRPC + HTTP/2 binary protocol
                             │ (50051/tcp)
┌────────────────────────────▼────────────────────────────────────┐
│                      gRPC Service Layer                          │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │  smc_grpc_service.py                                    │   │
│  │  ◆ SuperMemoriaCoreService (gRPC server)               │   │
│  │  ◆ Health checks (gRPC Health API)                      │   │
│  │  ◆ Reflection (grpcurl support)                         │   │
│  │  ◆ Threading safety (Lock per operation)                │   │
│  └──────────────────────────────────────────────────────────┘   │
│                             ▲                                    │
│                             │ IPC (in-process)                  │
└─────────────────────────────┼────────────────────────────────────┘
                              │
┌─────────────────────────────▼────────────────────────────────────┐
│                      Cache Core Layer                            │
│  ┌────────────────────────────────────────────────────────────┐  │
│  │  supermemoria_core.py                                     │  │
│  │  ┌──────────────────────────────────────────────────────┐ │  │
│  │  │ EdgeCore v6.3 (per-block metadata)                 │ │  │
│  │  │ • QD tracking (queue depth)                        │ │  │
│  │  │ • Debt accumulation (reliability metric)           │ │  │
│  │  │ • Spike detection (latency anomalies)              │ │  │
│  │  │ • EMI prediction (materialization ratio)           │ │  │
│  │  └──────────────────────────────────────────────────────┘ │  │
│  │                                                            │  │
│  │  ┌──────────────────────────────────────────────────────┐ │  │
│  │  │ Tiering Engine                                      │ │  │
│  │  │ ┌──────────────┐  ┌──────────────┐  ┌───────────┐ │ │  │
│  │  │ │  HOT Tier    │  │  WARM Tier   │  │ COLD Tier │ │ │  │
│  │  │ │ uncompressed │  │ LZ4 compress │  │ Persistent│ │ │  │
│  │  │ │  RAM         │  │  RAM         │  │ Storage   │ │ │  │
│  │  │ │  <10 µs      │  │  <500 µs     │  │ <10ms     │ │ │  │
│  │  │ └──────────────┘  └──────────────┘  └───────────┘ │ │  │
│  │  │                                                    │ │  │
│  │  └────────────────────────────────────────────────────┘ │  │
│  │                                                          │  │
│  │  ┌──────────────────────────────────────────────────────┐ │  │
│  │  │ LRU Eviction Policy                                 │ │  │
│  │  │ • Debt-weighted heaps (hot_used, warm_used)        │ │  │
│  │  │ • \"evict until fit\" guarantee                       │ │  │
│  │  │ • Prevents memory exhaustion                        │ │  │
│  │  └──────────────────────────────────────────────────────┘ │  │
│  │                                                          │  │
│  │  ┌──────────────────────────────────────────────────────┐ │  │
│  │  │ Compression Engine                                   │ │  │
│  │  │ • LZ4 frame (primary): 1-5 µs, 10-50x ratio         │ │  │
│  │  │ • Zlib (fallback): 100 µs, 50-100x ratio           │ │  │
│  │  │ • CRC32 validation (corruption detection)           │ │  │
│  │  └──────────────────────────────────────────────────────┘ │  │
│  │                                                          │  │
│  │  ┌──────────────────────────────────────────────────────┐ │  │
│  │  │ Telemetry (Low-impact monitoring)                   │ │  │
│  │  │ • Latency histogram (5000-item sliding window)      │ │  │
│  │  │ • Percentile approximation (K=200 samples)          │ │  │
│  │  │ • Per-tier utilization tracking                     │ │  │
│  │  └──────────────────────────────────────────────────────┘ │  │
│  └────────────────────────────────────────────────────────────┘  │
└──────────────────────┬──────────────────────────────────────────┘
                       │ Write callbacks
                       │ Read callbacks
┌──────────────────────▼──────────────────────────────────────────┐
│                  Persistent Storage Layer                        │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │ COLD Tier (offload_store)                               │   │
│  │ • Local filesystem (/var/smc/offload)                   │   │
│  │ • OR remote (S3, GCS, etc.)                             │   │
│  │ • Unlimited size (no memory constraint)                 │   │
│  └──────────────────────────────────────────────────────────┘   │
└──────────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────────┐
│                    Observability Layer                           │
│  ┌──────────────────────────────────────────────────────────┐    │
│  │ FastAPI Dashboard (smc_dashboard.py)                    │    │
│  │ • /health (Kubernetes liveness probe)                   │    │
│  │ • /metrics (Prometheus scrape)                          │    │
│  │ • /api/stats (JSON metrics)                             │    │
│  │ • /api/dashboard (dashboard data)                       │    │
│  │ • / (HTML UI)                                           │    │
│  └──────────────────────────────────────────────────────────┘    │
│                             ▲                                    │
│        ┌────────────────────┼────────────────────┐               │
│        │                    │                    │               │
│  ┌─────▼──┐          ┌─────▼──┐         ┌──────▼───┐            │
│  │Prometheus│         │Grafana │        │ Customer │            │
│  │(metrics) │         │(viz)   │        │(alerts)  │            │
│  └──────────┘         └────────┘        └──────────┘            │
└──────────────────────────────────────────────────────────────────┘
```

---

## Data Flow

### Write Path: Create Block

```
Client Request
    │
    ▼
CreateBlock(file_id, offset, data)
    │
    ├─ [LOCK] Acquire core_lock
    │
    ├─ Compress data
    │   ├─ LZ4 encode (fast path)
    │   ├─ Check compression ratio
    │   └─ Calculate CRC32
    │
    ├─ Decide Tier (based on ratio & available space)
    │   ├─ If ratio < 0.75 and space → WARM
    │   └─ If space → HOT
    │
    ├─ LRU Eviction (if needed)
    │   └─ Evict until fit: WARM → COLD → disk
    │
    ├─ Store Block
    │   ├─ Allocate in cache
    │   ├─ Update tier counters
    │   └─ Push to LRU heap
    │
    ├─ Record in Block metadata
    │   ├─ EdgeCore state
    │   ├─ Tier assignment
    │   ├─ Timestamps
    │   └─ Offload tag
    │
    ├─ [UNLOCK] Release core_lock
    │
    └─ Return success

Memory State After:
┌─────────────────────────────────┐
│ hot_used += len(raw)            │
│ or                              │
│ warm_used += len(compressed)    │
│                                 │
│ blocks[(file_id, offset)] = Block
└─────────────────────────────────┘
```

### Read Path: Access Block

```
Client Request
    │
    ▼
AccessBlock(file_id, offset, crc_fail?)
    │
    ├─ [LOCK] Acquire core_lock
    │
    ├─ Lookup block in cache
    │   └─ blocks[(file_id, offset)]
    │
    ├─ Fetch data (tier-dependent)
    │   ├─ HOT: direct return raw
    │   ├─ WARM: LZ4 decompress + CRC check
    │   └─ COLD: offload_read_cb() → disk
    │
    ├─ Update Access Metadata
    │   ├─ last_access_us = now()
    │   ├─ access_count += 1
    │   └─ Push to LRU
    │
    ├─ Run EdgeCore cycle
    │   ├─ Update latency_hist
    │   ├─ Calculate debt (error recovery)
    │   ├─ Detect spike (p99 latency)
    │   ├─ Update QD (queue depth)
    │   └─ Calculate EMI (materialization probability)
    │
    ├─ Decide Tiering
    │   ├─ If desired_tier != current_tier
    │   │   ├─ Promote to HOT?
    │   │   ├─ Demote to WARM?
    │   │   └─ Demote to COLD?
    │   └─ Execute move (with LRU eviction)
    │
    ├─ Record Telemetry
    │   ├─ latency_us in histogram
    │   ├─ spike count
    │   └─ CRC fail count
    │
    ├─ [UNLOCK] Release core_lock
    │
    └─ Return data + latency

Performance Impact:
┌─────────────────────────────────┐
│ HOT:   5-10 µs (no overhead)   │
│ WARM:  200-500 µs (LZ4)         │
│ COLD:  5-10 ms (disk I/O)      │
└─────────────────────────────────┘
```

### Eviction Path: LRU Triggered

```
evict_if_needed(needed_hot, needed_warm)
    │
    ├─ While hot_used + needed_hot > hot_cap
    │   │
    │   └─ Evict from HOT
    │       ├─ Pop oldest from lru_hot heap
    │       ├─ Get corresponding Block
    │       ├─ Move to WARM tier
    │       │   ├─ Compress raw → compressed
    │       │   ├─ Update warm_used
    │       │   └─ Push to lru_warm
    │       └─ Update block.tier
    │
    └─ While warm_used + needed_warm > warm_cap
        │
        └─ Evict from WARM
            ├─ Pop oldest from lru_warm heap
            ├─ Get corresponding Block
            ├─ Move to COLD tier
            │   ├─ Call offload_write_cb(fid, off, data)
            │   ├─ Write to persistent storage
            │   └─ Clear memory
            └─ Update block.tier = COLD

Guarantee: After eviction, memory constraints satisfied
```

---

## Memory Model

```
┌─────────────────────────────────────────────────────┐
│           DDR Capacity (512MB default)              │
├─────────────────────────────────────────────────────┤
│                                                     │
│  ┌──────────────────────────────┐  ┌─────────────┐ │
│  │      HOT Tier                │  │ WARM Tier   │ │
│  │ (30% = ~154MB uncompressed)  │  │ (40% = ~205 │ │
│  │                              │  │  MB LZ4)    │ │
│  │ Block sizes: typically 4-64KB│  │             │ │
│  │ Access time: <10 µs          │  │ Ratio: 10-5 │ │
│  │ Residency: long (months)     │  │ 0x smaller  │ │
│  │ Use case: working set        │  │ Access: <50 │ │
│  │                              │  │ 0 µs        │ │
│  └──────────────────────────────┘  └─────────────┘ │
│                                                     │
│  (Remaining 30%: Prometheus, OS, etc.)              │
│                                                     │
└─────────────────────────────────────────────────────┘
        ▼ Eviction when full
┌─────────────────────────────────────────────────────┐
│  COLD Tier (Persistent Storage, unlimited)          │
│  • Filesystem: /var/smc/offload                     │
│  • S3: s3://bucket/offload/                         │
│  • Access time: 1-10 ms (network/disk I/O)         │
└─────────────────────────────────────────────────────┘
```

---

## Concurrency Model

### Thread Safety Strategy

```
SuperMemoriaCoreService (gRPC handler)
    │
    ├─ Multiple gRPC workers (10-20 threads)
    │
    └─ core_lock (threading.Lock)
        │
        ├─ Protects: blocks dict, hot_used, warm_used
        ├─ Protects: lru_hot, lru_warm heaps
        ├─ Protects: EdgeCore state updates
        │
        └─ Held duration: operation time
            ├─ CreateBlock: 50-200 µs
            ├─ AccessBlock: 5-500 µs
            └─ GetMetrics: 500 µs - 1 ms

GIL Impact:
• Python GIL acquired during core_lock hold
• Lock duration small → minimal contention
• Typical: <1% thread wait time

Recommendation for production:
• Upgrade to Rust v2.0 (no GIL)
• Use rayon for true parallelism
• Multi-threaded performance without contention
```

---

## Telemetry & Observability

### Metrics Collected

```
Per-Request (inline, low cost):
├─ Latency (µs)
├─ Spike detection (p99 threshold)
├─ CRC failure flag
└─ Access type (READ/WRITE/PREFETCH)

Per-Block (updated on access):
├─ EdgeCore state
│   ├─ QD (queue depth)
│   ├─ Debt (0-1, reliability)
│   ├─ Status (active=1, offloaded=2)
│   └─ EMI frequency (0-1, materialization)
├─ Access count
├─ Materialization count
└─ Last access timestamp

Snapshot (aggregated, 15s interval):
├─ Tier distribution (hot/warm/cold blocks)
├─ Memory usage (hot_bytes, warm_bytes, ddr_used)
├─ Latency percentiles (avg, p95, p99)
├─ Health metrics (avg debt, avg EMI, spikes, CRC fails)
└─ Service metrics (request count, error count)
```

### Prometheus Exposition

```
# HELP smc_ddr_used_bytes DDR memory used (bytes)
# TYPE smc_ddr_used_bytes gauge
smc_ddr_used_bytes 268435456

# HELP smc_hot_blocks Number of blocks in HOT tier
# TYPE smc_hot_blocks gauge
smc_hot_blocks 1024

# HELP smc_warm_blocks Number of blocks in WARM tier
# TYPE smc_warm_blocks gauge
smc_warm_blocks 2048

# ... (more metrics)

# HELP smc_latency_us Access latency (microseconds)
# TYPE smc_latency_us histogram
smc_latency_us_bucket{le="1"} 0
smc_latency_us_bucket{le="10"} 5000
smc_latency_us_bucket{le="100"} 9800
smc_latency_us_bucket{le="1000"} 9950
smc_latency_us_bucket{le="+Inf"} 10000
smc_latency_us_sum 450000
smc_latency_us_count 10000
```

---

## Failure Modes & Recovery

### Memory Exhaustion

```
Scenario: hot_used + incoming_block > hot_cap

Prevention:
1. _evict_if_needed() called BEFORE create_block()
2. LRU heaps guarantee eviction "until fit"
3. Memory invariant enforced: hot_used ≤ hot_cap

Recovery:
• Automatic: LRU pops oldest blocks from HOT
• Demote to WARM tier (if space)
• Demote to COLD tier (persistent)
• Never allocate without space guarantee
```

### Data Corruption

```
Scenario: WARM block bit-flips on disk

Detection:
1. LZ4 decompress fails → exception
2. CRC32 mismatch → ValueError
3. Size mismatch after decompress → ValueError

Recovery:
• Exception caught in AccessBlock()
• Set crc_fail=True in EdgeCore
• Block.debt increases (reliability metric)
• Block marked for eviction/reload
```

### Tier Thrashing

```
Scenario: Block bounces HOT ↔ WARM ↔ COLD

Prevention:
1. MIN_RESIDENCY_US (1 sec default)
   └─ Block must age before demotion
2. EMI frequency (materialization probability)
   └─ Data that's frequently accessed stays HOT
3. Debt weighting in LRU
   └─ Unhealthy blocks deprioritized

Result: Stable tier assignments (days/weeks)
```

---

## Future: Rust Migration

When moving to v2.0 (Rust core):

```
Current (Python):
┌──────────────────┐
│ Python process   │
├──────────────────┤
│ SuperMemoriaCore │ (pure Python)
│ + GIL contention │
│ ~100k ops/sec    │
└──────────────────┘

Future (Rust v2.0):
┌──────────────────────────┐
│ Python process           │
├──────────────────────────┤
│ gRPC server (Python)     │
│ threading.Lock          │
└────────────┬─────────────┘
             │ FFI (PyO3)
┌────────────▼─────────────┐
│ Rust native extension    │
├──────────────────────────┤
│ SuperMemoriaCoreRust     │ (Rust)
│ DashMap (thread-safe)    │
│ BTreeMap (cache-friendly)│
│ rayon (parallelism)      │
│ ~1M+ ops/sec             │
└──────────────────────────┘

API remains identical:
✓ gRPC interface unchanged
✓ Docker containers unchanged
✓ Prometheus metrics unchanged
✓ Just swap the core implementation
```

---

## Summary: Why This Architecture Works

1. **Simplicity**: Monolithic core, not distributed
2. **Performance**: Cache-friendly data structures (heaps, dicts)
3. **Reliability**: CRC32 checks, debt tracking, memory bounds
4. **Observability**: Prometheus built-in, easy to monitor
5. **Evolvability**: Clear path to Rust without API changes
6. **Production-Ready**: Tested patterns (gRPC, FastAPI, Docker)

---

*SuperMemoriaCore v1.3 Architecture Document*
*January 2026*
