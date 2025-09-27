# MCP Memory Service - Development Roadmap

## 🚨 Critical Issue: Error Propagation & Data Loss Prevention

### Current Problem
- Service returns success even when database operations fail
- Silent data loss occurring when Turso writes fail
- No retry mechanism for transient failures
- Blocking on database writes causes timeouts

### Identified Root Causes
1. **Error Swallowing**: `memory_core.py` methods return `None/False` but server treats as success
2. **No Success Checking**: Server doesn't check `MCPToolResult.success` field properly
3. **Synchronous Blocking**: Direct database writes block the MCP response
4. **No Retry Logic**: Single failure = permanent data loss

---

## 📋 Implementation Plan: Buffered Async Memory Service

### Phase 1: Local Buffer Architecture
**Goal**: Immediate response with eventual consistency

#### 1.1 Memory Write Buffer
```python
# src/core/buffer.py
class MemoryBuffer:
    """Local write buffer with persistence"""

    def __init__(self):
        self.pending_queue = asyncio.Queue()
        self.retry_queue = asyncio.PriorityQueue()  # (retry_count, timestamp, item)
        self.local_cache = {}  # Quick lookups
        self.persist_file = Path("~/.mcp/memory_buffer.json")

    async def add(self, memory: Memory) -> str:
        """Add to buffer and return immediately"""
        memory_id = str(uuid.uuid4())
        await self.pending_queue.put({
            'id': memory_id,
            'memory': memory,
            'timestamp': time.time(),
            'attempts': 0
        })
        self.local_cache[memory_id] = memory
        await self.persist_buffer()  # Async persist to disk
        return memory_id
```

#### 1.2 Background Worker
```python
# src/core/writer.py
class AsyncMemoryWriter:
    """Background worker for processing buffer"""

    def __init__(self, buffer: MemoryBuffer, memory_core: MemoryCore):
        self.buffer = buffer
        self.memory_core = memory_core
        self.running = False
        self.max_retries = 3
        self.retry_delays = [1, 5, 30]  # Exponential backoff

    async def start(self):
        """Start background processing"""
        self.running = True
        asyncio.create_task(self.process_pending())
        asyncio.create_task(self.process_retries())

    async def process_pending(self):
        """Process pending writes"""
        while self.running:
            try:
                item = await self.buffer.pending_queue.get()
                success = await self.write_with_verification(item)
                if not success:
                    await self.schedule_retry(item)
            except Exception as e:
                logger.error(f"Write failed: {e}")
                await self.schedule_retry(item)
```

### Phase 2: Verification & Retry System

#### 2.1 Write Verification
```python
async def write_with_verification(self, item: dict) -> bool:
    """Write and verify the operation succeeded"""
    try:
        # Write to database
        result = await self.memory_core.add_memory(item['memory'])

        # Verify write succeeded
        if result and result.success:
            # Double-check by reading back
            verification = await self.memory_core.get_memory(item['id'])
            if verification:
                await self.buffer.mark_completed(item['id'])
                return True

        return False
    except Exception as e:
        logger.error(f"Write verification failed: {e}")
        return False
```

#### 2.2 Retry Logic
```python
async def schedule_retry(self, item: dict):
    """Schedule item for retry with backoff"""
    item['attempts'] += 1

    if item['attempts'] >= self.max_retries:
        await self.handle_permanent_failure(item)
        return

    delay = self.retry_delays[min(item['attempts']-1, len(self.retry_delays)-1)]
    retry_time = time.time() + delay

    await self.buffer.retry_queue.put((
        retry_time,
        item['attempts'],
        item
    ))

    # Persist to disk for crash recovery
    await self.buffer.persist_buffer()
```

### Phase 3: Fast Response Implementation

#### 3.1 Updated MCP Server Handler
```python
async def handle_memory_add(self, title: str, content: str, **kwargs) -> Dict:
    """Add memory with immediate response"""
    try:
        # Quick validation
        memory = Memory(
            title=title,
            content=content,
            memory_type=kwargs.get('memory_type', 'interaction'),
            **kwargs
        )

        # Add to buffer (non-blocking)
        memory_id = await self.buffer.add(memory)

        # Return immediately
        return {
            "success": True,
            "memory_id": memory_id,
            "status": "queued",
            "message": "Memory queued for storage"
        }

    except ValidationError as e:
        # Only fail on validation errors
        return {
            "success": False,
            "error": str(e),
            "message": "Invalid memory format"
        }
```

#### 3.2 Status Checking
```python
async def handle_memory_status(self, memory_id: str) -> Dict:
    """Check status of buffered memory"""
    status = await self.buffer.get_status(memory_id)
    return {
        "success": True,
        "memory_id": memory_id,
        "status": status,  # "pending", "retrying", "completed", "failed"
        "attempts": status.get('attempts', 0),
        "last_error": status.get('error')
    }
```

### Phase 4: Local Persistence & Recovery

#### 4.1 Buffer Persistence
```python
class PersistentBuffer:
    """Buffer with local file persistence"""

    async def persist_buffer(self):
        """Save buffer state to disk"""
        state = {
            'pending': list(self.pending_queue._queue),
            'retry': list(self.retry_queue._queue),
            'cache': {k: v.to_dict() for k, v in self.local_cache.items()},
            'timestamp': time.time()
        }

        # Atomic write with temp file
        temp_file = self.persist_file.with_suffix('.tmp')
        async with aiofiles.open(temp_file, 'w') as f:
            await f.write(json.dumps(state, indent=2))

        # Atomic rename
        temp_file.rename(self.persist_file)

    async def restore_buffer(self):
        """Restore from disk on startup"""
        if not self.persist_file.exists():
            return

        async with aiofiles.open(self.persist_file) as f:
            state = json.loads(await f.read())

        # Restore queues
        for item in state['pending']:
            await self.pending_queue.put(item)
        for item in state['retry']:
            await self.retry_queue.put(item)

        self.local_cache = state['cache']
        logger.info(f"Restored {len(state['pending'])} pending, {len(state['retry'])} retry items")
```

#### 4.2 Crash Recovery
```python
async def initialize_server(self):
    """Initialize with recovery"""
    # Restore any persisted buffer
    await self.buffer.restore_buffer()

    # Start background writer
    self.writer = AsyncMemoryWriter(self.buffer, self.memory_core)
    await self.writer.start()

    # Process any recovered items
    if self.buffer.has_pending():
        logger.info(f"Processing {self.buffer.pending_count()} recovered items")
```

### Phase 5: Connection Pool & Health Monitoring

#### 5.1 Enhanced Connection Pool
```python
class ResilientConnectionPool:
    """Connection pool with health monitoring"""

    def __init__(self, database_url: str, auth_token: str):
        self.database_url = database_url
        self.auth_token = auth_token
        self.connections = []
        self.healthy = True
        self.last_health_check = 0
        self.health_check_interval = 30  # seconds

    async def get_connection(self):
        """Get connection with health check"""
        # Periodic health check
        if time.time() - self.last_health_check > self.health_check_interval:
            await self.check_health()

        if not self.healthy:
            raise ConnectionError("Database unhealthy")

        return await self._get_or_create_connection()

    async def check_health(self):
        """Check database health"""
        try:
            conn = await self._create_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT 1")
            cursor.fetchone()
            self.healthy = True
            self.last_health_check = time.time()
        except Exception as e:
            logger.error(f"Health check failed: {e}")
            self.healthy = False
            # Trigger reconnection attempts
            asyncio.create_task(self.reconnect_loop())
```

#### 5.2 Circuit Breaker
```python
class CircuitBreaker:
    """Prevent cascading failures"""

    def __init__(self, failure_threshold=5, recovery_timeout=60):
        self.failure_count = 0
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.last_failure_time = 0
        self.state = "closed"  # closed, open, half-open

    async def call(self, func, *args, **kwargs):
        """Execute with circuit breaker"""
        if self.state == "open":
            if time.time() - self.last_failure_time > self.recovery_timeout:
                self.state = "half-open"
            else:
                raise CircuitOpenError("Circuit breaker is open")

        try:
            result = await func(*args, **kwargs)
            if self.state == "half-open":
                self.state = "closed"
                self.failure_count = 0
            return result

        except Exception as e:
            self.failure_count += 1
            self.last_failure_time = time.time()

            if self.failure_count >= self.failure_threshold:
                self.state = "open"
                logger.error(f"Circuit breaker opened after {self.failure_count} failures")

            raise
```

### Phase 6: Monitoring & Metrics

#### 6.1 Buffer Metrics
```python
class BufferMetrics:
    """Track buffer performance"""

    def __init__(self):
        self.writes_queued = 0
        self.writes_completed = 0
        self.writes_failed = 0
        self.retry_count = 0
        self.avg_write_time = 0
        self.queue_depth = 0

    async def get_metrics(self) -> Dict:
        """Get current metrics"""
        return {
            "queued": self.writes_queued,
            "completed": self.writes_completed,
            "failed": self.writes_failed,
            "retries": self.retry_count,
            "success_rate": self.writes_completed / max(self.writes_queued, 1),
            "queue_depth": self.queue_depth,
            "avg_write_time_ms": self.avg_write_time * 1000
        }
```

#### 6.2 New MCP Tool: buffer_status
```python
{
    "name": "buffer_status",
    "description": "Get buffer and connection status",
    "inputSchema": {
        "type": "object",
        "properties": {
            "include_metrics": {"type": "boolean", "default": true},
            "include_pending": {"type": "boolean", "default": false}
        }
    }
}
```

---

## 📈 Expected Improvements

### Performance
- **Response Time**: <10ms (immediate buffer add) vs current 100-500ms
- **Throughput**: 1000+ memories/second buffering capacity
- **Reliability**: 99.9% eventual write success with retries

### Reliability
- **No Silent Failures**: All failures logged and retried
- **Crash Recovery**: Persistent buffer survives restarts
- **Circuit Breaker**: Prevents cascade failures
- **Health Monitoring**: Proactive connection management

### User Experience
- **Instant Response**: No blocking on database writes
- **Status Tracking**: Check status of pending writes
- **Transparent Retries**: Automatic retry with backoff
- **Metrics Visibility**: Monitor buffer performance

---

## 🚀 Implementation Timeline

### Week 1: Core Buffer System
- [ ] Implement `MemoryBuffer` class
- [ ] Create `AsyncMemoryWriter` worker
- [ ] Add basic retry logic
- [ ] Test with simulated failures

### Week 2: Persistence & Recovery
- [ ] Implement buffer persistence
- [ ] Add crash recovery
- [ ] Create health monitoring
- [ ] Add circuit breaker

### Week 3: Integration & Testing
- [ ] Update MCP handlers
- [ ] Add new status tools
- [ ] Comprehensive testing
- [ ] Performance benchmarking

### Week 4: Production Hardening
- [ ] Add metrics collection
- [ ] Implement monitoring
- [ ] Load testing
- [ ] Documentation

---

## 🔧 Configuration

### Environment Variables
```bash
# Buffer Configuration
BUFFER_MAX_SIZE=10000           # Max items in buffer
BUFFER_PERSIST_PATH=~/.mcp/buffer.json
BUFFER_PERSIST_INTERVAL=5       # Seconds between persist

# Retry Configuration
RETRY_MAX_ATTEMPTS=3
RETRY_DELAYS=1,5,30            # Seconds between retries
RETRY_PERMANENT_FAILURE_LOG=~/.mcp/failures.log

# Connection Configuration
CONNECTION_POOL_SIZE=5
CONNECTION_HEALTH_CHECK_INTERVAL=30
CONNECTION_TIMEOUT=10

# Circuit Breaker
CIRCUIT_FAILURE_THRESHOLD=5
CIRCUIT_RECOVERY_TIMEOUT=60
```

---

## 📚 References

### Design Patterns
- **Write-Ahead Logging**: Buffer writes before database
- **Circuit Breaker**: Prevent cascade failures
- **Retry with Exponential Backoff**: Handle transient failures
- **Event Sourcing**: Track all state changes

### Technologies
- `asyncio.Queue`: Non-blocking queue operations
- `aiofiles`: Async file I/O for persistence
- `libsql`: Turso database client
- `asyncio.PriorityQueue`: Retry scheduling

### Similar Systems
- Redis Write Buffer
- Kafka Producer Buffer
- PostgreSQL WAL
- RabbitMQ Persistent Queues

---

## ⚠️ Critical Considerations

### Data Consistency
- Memories may be read before fully written
- Need versioning for updates
- Handle duplicate detection

### Memory Management
- Buffer size limits
- Memory pressure monitoring
- Graceful degradation

### Error Handling
- Permanent failure handling
- Data corruption recovery
- Partial write recovery

### Security
- Buffer file permissions
- Credential handling in retries
- Audit logging

---

## 🎯 Success Criteria

1. **Zero Data Loss**: No memory lost even with crashes
2. **Fast Response**: <10ms response time for writes
3. **High Availability**: 99.9% uptime with retries
4. **Observability**: Full metrics and monitoring
5. **Maintainability**: Clean, documented, testable code

---

## 📝 Notes

This roadmap addresses the critical issue of silent data loss by implementing a robust buffered write system with verification and retry logic. The async nature ensures fast responses while maintaining data integrity through eventual consistency.

The implementation should be done incrementally, starting with the core buffer system and gradually adding resilience features. Each phase should be thoroughly tested before moving to the next.

Priority should be given to preventing data loss over performance optimization. The system should fail loudly rather than silently lose data.