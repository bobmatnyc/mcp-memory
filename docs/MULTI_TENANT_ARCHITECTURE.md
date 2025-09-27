# Multi-Tenant Architecture for Memory Service API

## Overview

This document describes the multi-tenant architecture for the Memory Service API, enabling complete isolation of user data while maintaining high performance and scalability. The system supports deployment on Fly.io with the ability to handle thousands of concurrent users.

## Core Principles

1. **Complete Data Isolation**: Each tenant's data is completely isolated from other tenants
2. **Transparent Multi-Tenancy**: The API automatically handles tenant context without explicit user_id in every call
3. **Performance at Scale**: Efficient indexing and query patterns for sub-100ms response times
4. **Security by Default**: Zero-trust architecture with defense in depth
5. **Cost Attribution**: Track usage and costs per tenant for billing purposes

## Database Schema Changes

### Primary Tables with Tenant Support

All tables receive a `user_id` column to enable multi-tenant isolation:

```sql
-- Entities table (people, organizations, projects, etc.)
ALTER TABLE entities ADD COLUMN user_id TEXT NOT NULL;
CREATE INDEX idx_entities_user_id ON entities(user_id);
CREATE INDEX idx_entities_user_id_type ON entities(user_id, entity_type);
CREATE INDEX idx_entities_user_id_active ON entities(user_id, active);

-- Memories table (all memory records)
ALTER TABLE memories ADD COLUMN user_id TEXT NOT NULL;
CREATE INDEX idx_memories_user_id ON memories(user_id);
CREATE INDEX idx_memories_user_id_type ON memories(user_id, memory_type);
CREATE INDEX idx_memories_user_id_entity ON memories(user_id, entity_id);
CREATE INDEX idx_memories_user_id_created ON memories(user_id, created_at DESC);

-- Interactions table (conversation history)
ALTER TABLE interactions ADD COLUMN user_id TEXT NOT NULL;
CREATE INDEX idx_interactions_user_id ON interactions(user_id);
CREATE INDEX idx_interactions_user_id_created ON interactions(user_id, created_at DESC);

-- Learned patterns table (user-specific patterns)
ALTER TABLE learned_patterns ADD COLUMN user_id TEXT NOT NULL;
CREATE INDEX idx_learned_patterns_user_id ON learned_patterns(user_id);
CREATE INDEX idx_learned_patterns_user_id_active ON learned_patterns(user_id, is_active);
```

### New Multi-Tenant Support Tables

```sql
-- User accounts table
CREATE TABLE users (
    id TEXT PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    name TEXT,
    organization TEXT,
    api_key_hash TEXT UNIQUE,
    oauth_provider TEXT,
    oauth_id TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    is_active BOOLEAN DEFAULT TRUE,
    metadata JSON
);
CREATE INDEX idx_users_email ON users(email);
CREATE INDEX idx_users_api_key ON users(api_key_hash);

-- API keys table (supports multiple keys per user)
CREATE TABLE api_keys (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    key_hash TEXT UNIQUE NOT NULL,
    name TEXT,
    permissions JSON DEFAULT '["read", "write"]',
    rate_limit_per_minute INTEGER DEFAULT 60,
    rate_limit_per_day INTEGER DEFAULT 10000,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    last_used_at DATETIME,
    expires_at DATETIME,
    is_active BOOLEAN DEFAULT TRUE
);
CREATE INDEX idx_api_keys_hash ON api_keys(key_hash);
CREATE INDEX idx_api_keys_user ON api_keys(user_id);

-- Usage tracking table
CREATE TABLE usage_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(id),
    endpoint TEXT NOT NULL,
    method TEXT NOT NULL,
    tokens_used INTEGER DEFAULT 0,
    response_time_ms INTEGER,
    status_code INTEGER,
    error_message TEXT,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    metadata JSON
);
CREATE INDEX idx_usage_user_time ON usage_metrics(user_id, timestamp DESC);
CREATE INDEX idx_usage_user_endpoint ON usage_metrics(user_id, endpoint);

-- Rate limiting table (for distributed rate limiting)
CREATE TABLE rate_limits (
    user_id TEXT NOT NULL,
    window_start DATETIME NOT NULL,
    window_type TEXT NOT NULL, -- 'minute' or 'day'
    request_count INTEGER DEFAULT 0,
    PRIMARY KEY (user_id, window_start, window_type)
);
CREATE INDEX idx_rate_limits_user ON rate_limits(user_id);
```

## Authentication Strategy

### Phase 1: API Key Authentication (Immediate Implementation)

Simple, secure API key authentication suitable for programmatic access:

```python
# Request header
Authorization: Bearer sk_live_xxxxxxxxxxxxxxxxxxxxxx

# API Key Structure
sk_[environment]_[random_32_chars]
- environment: live, test, dev
- random: cryptographically secure random string
```

**API Key Lifecycle:**
1. Generation: User requests key through web portal or CLI
2. Hashing: Store only bcrypt/argon2 hash in database
3. Rotation: Support key rotation without downtime
4. Revocation: Immediate invalidation with audit log

### Phase 2: JWT Token Support (Future Enhancement)

For web applications and advanced use cases:

```python
# JWT Claims
{
  "sub": "user_id",
  "email": "user@example.com",
  "permissions": ["read", "write"],
  "exp": 1234567890,
  "iat": 1234567800,
  "tenant_id": "org_123"  # For organizational accounts
}
```

### OAuth 2.0 Integration (Future)

Support for Google, GitHub, Microsoft identity providers for web UI access.

## Query Isolation Patterns

### Automatic Tenant Filtering

All database queries automatically include user_id filtering:

```python
class MultiTenantMemoryCore:
    async def get_entities(self, user_id: str, entity_type: Optional[str] = None):
        query = "SELECT * FROM entities WHERE user_id = ?"
        params = [user_id]

        if entity_type:
            query += " AND entity_type = ?"
            params.append(entity_type)

        query += " AND active = 1 ORDER BY updated_at DESC"
        return await self.execute_query(query, params)
```

### Row-Level Security Rules

1. **Read Access**: Users can only read their own data
2. **Write Access**: Users can only modify their own data
3. **Cross-Reference Validation**: Foreign keys must belong to same user
4. **Bulk Operations**: Automatically scoped to user's data

### Query Optimization

```sql
-- Composite indexes for common query patterns
CREATE INDEX idx_entities_user_name ON entities(user_id, name);
CREATE INDEX idx_memories_user_importance ON memories(user_id, importance DESC);
CREATE INDEX idx_interactions_user_session ON interactions(user_id, session_id);

-- Partitioning strategy for large scale (future)
-- Consider partitioning by user_id hash for > 1M users
```

## Buffer Isolation

### Per-User Buffer Instances

Each user gets an isolated buffer for batch operations:

```python
class UserBufferManager:
    def __init__(self):
        self._buffers: Dict[str, MemoryBuffer] = {}
        self._locks: Dict[str, asyncio.Lock] = {}

    async def get_buffer(self, user_id: str) -> MemoryBuffer:
        if user_id not in self._buffers:
            self._buffers[user_id] = MemoryBuffer(
                max_size=100,
                flush_interval=60,
                user_id=user_id
            )
        return self._buffers[user_id]
```

### Buffer Persistence

- Store buffers in Redis/Valkey for distributed systems
- Persist to disk for single-instance deployments
- Automatic recovery after crashes

## Rate Limiting Strategy

### Per-User Limits

```python
DEFAULT_LIMITS = {
    "free": {
        "per_minute": 20,
        "per_day": 1000,
        "max_entities": 100,
        "max_memories": 1000
    },
    "pro": {
        "per_minute": 60,
        "per_day": 10000,
        "max_entities": 1000,
        "max_memories": 10000
    },
    "enterprise": {
        "per_minute": 300,
        "per_day": 100000,
        "max_entities": -1,  # Unlimited
        "max_memories": -1
    }
}
```

### Implementation

Using sliding window rate limiting with Redis/in-memory fallback:

```python
class RateLimiter:
    async def check_rate_limit(self, user_id: str, tier: str = "free"):
        limits = DEFAULT_LIMITS[tier]

        # Check minute window
        minute_key = f"rate:{user_id}:minute:{datetime.now().minute}"
        minute_count = await self.redis.incr(minute_key)
        await self.redis.expire(minute_key, 60)

        if minute_count > limits["per_minute"]:
            raise RateLimitExceeded("Minute limit exceeded")

        # Check daily window
        day_key = f"rate:{user_id}:day:{datetime.now().date()}"
        day_count = await self.redis.incr(day_key)
        await self.redis.expire(day_key, 86400)

        if day_count > limits["per_day"]:
            raise RateLimitExceeded("Daily limit exceeded")
```

## Cost Allocation

### Usage Tracking

Track the following metrics per user:

1. **API Calls**: Count and response times
2. **Storage**: Number of entities, memories, interactions
3. **Compute**: Token usage for AI operations
4. **Bandwidth**: Data transfer in/out

### Billing Integration

```python
class UsageTracker:
    async def track_usage(self, user_id: str, operation: str, details: dict):
        await self.db.execute("""
            INSERT INTO usage_metrics
            (user_id, endpoint, method, tokens_used, response_time_ms, timestamp)
            VALUES (?, ?, ?, ?, ?, ?)
        """, [user_id, details.endpoint, details.method,
              details.tokens, details.response_time, datetime.now()])

    async def get_monthly_usage(self, user_id: str) -> UsageReport:
        # Aggregate usage for billing
        return await self.aggregate_usage(user_id, period="month")
```

## Security Considerations

### Defense in Depth

1. **API Gateway**: Rate limiting, DDoS protection at edge
2. **Authentication Layer**: Validate all requests
3. **Authorization Layer**: Check permissions for operations
4. **Query Layer**: Automatic user_id injection
5. **Database Layer**: Row-level security rules

### Security Best Practices

1. **Input Validation**: Sanitize all user inputs
2. **SQL Injection Prevention**: Use parameterized queries only
3. **Audit Logging**: Log all data modifications
4. **Encryption**: TLS for transit, consider encryption at rest
5. **Key Management**: Rotate API keys regularly
6. **CORS Policy**: Restrict to known domains

## Deployment Architecture

### Single-Instance (Fly.io)

```
┌─────────────┐
│   Client    │
└──────┬──────┘
       │ HTTPS
       ↓
┌─────────────┐
│  Fly Proxy  │
└──────┬──────┘
       │
       ↓
┌─────────────┐
│  FastAPI    │
│   Server    │
├─────────────┤
│   Memory    │
│    Core     │
├─────────────┤
│   Turso     │
│  Database   │
└─────────────┘
```

### Multi-Instance (Future)

```
┌─────────────┐
│  Clients    │
└──────┬──────┘
       │
       ↓
┌─────────────┐
│ Load Balancer│
└──────┬──────┘
       │
   ┌───┴───┐
   ↓       ↓
┌──────┐ ┌──────┐
│ API  │ │ API  │
│ Node │ │ Node │
└──┬───┘ └──┬───┘
   │        │
   └───┬────┘
       ↓
┌─────────────┐
│   Redis     │ (Shared State)
├─────────────┤
│   Turso     │ (Database)
└─────────────┘
```

## Migration Path

### Step 1: Database Migration
1. Add user_id columns to all tables
2. Create indexes for performance
3. Backfill existing data with default user

### Step 2: API Implementation
1. Deploy multi-tenant API server
2. Implement authentication middleware
3. Add tenant context to all operations

### Step 3: Client Migration
1. Update MCP server to use API endpoint
2. Add API key configuration
3. Test with multiple users

### Step 4: Monitoring
1. Set up usage tracking
2. Monitor performance metrics
3. Alert on anomalies

## Performance Targets

- **Latency**: < 100ms p95 for reads, < 200ms p95 for writes
- **Throughput**: 1000 requests/second per instance
- **Availability**: 99.9% uptime SLA
- **Scalability**: Support 10,000 concurrent users

## Configuration Examples

### Local MCP Client Configuration

```json
{
  "mcpServers": {
    "memory": {
      "command": "python",
      "args": ["-m", "memory_client"],
      "env": {
        "MEMORY_API_URL": "https://memory-api.fly.dev",
        "MEMORY_API_KEY": "sk_live_xxxxxxxxxxxxxx"
      }
    }
  }
}
```

### Environment Variables

```env
# API Server Configuration
DATABASE_URL=libsql://your-db.turso.io
DATABASE_AUTH_TOKEN=your-auth-token
REDIS_URL=redis://localhost:6379
JWT_SECRET_KEY=your-secret-key
API_PORT=8000

# Rate Limiting
DEFAULT_RATE_LIMIT_PER_MINUTE=60
DEFAULT_RATE_LIMIT_PER_DAY=10000

# Feature Flags
ENABLE_OAUTH=false
ENABLE_METRICS=true
ENABLE_AUDIT_LOG=true
```

## Monitoring and Observability

### Key Metrics

1. **Per-User Metrics**:
   - Request count and latency
   - Error rates
   - Storage usage
   - Active sessions

2. **System Metrics**:
   - Database connection pool utilization
   - Memory usage
   - CPU utilization
   - Disk I/O

3. **Business Metrics**:
   - Daily active users
   - API key usage
   - Feature adoption
   - Churn rate

### Logging Strategy

```python
# Structured logging with tenant context
logger.info("Operation completed", extra={
    "user_id": user_id,
    "operation": "create_memory",
    "duration_ms": duration,
    "status": "success"
})
```

## Error Handling

### User-Facing Errors

```python
class TenantError(Exception):
    """Base class for tenant-related errors"""
    pass

class TenantNotFound(TenantError):
    """User/tenant does not exist"""
    pass

class TenantQuotaExceeded(TenantError):
    """User has exceeded their quota"""
    pass

class TenantAccessDenied(TenantError):
    """User lacks permission for operation"""
    pass
```

### Error Response Format

```json
{
  "error": {
    "code": "RATE_LIMIT_EXCEEDED",
    "message": "API rate limit exceeded",
    "details": {
      "limit": 60,
      "window": "minute",
      "retry_after": 45
    }
  }
}
```

## Testing Strategy

### Unit Tests
- Test tenant isolation in queries
- Verify authentication/authorization
- Test rate limiting logic

### Integration Tests
- Multi-user scenarios
- Cross-tenant isolation verification
- Load testing with multiple tenants

### Security Tests
- Penetration testing for tenant isolation
- API key security validation
- SQL injection attempts

## Future Enhancements

1. **Multi-Organization Support**: Hierarchical tenancy
2. **Data Residency**: Regional data storage
3. **Advanced Analytics**: Per-tenant analytics dashboard
4. **Backup/Restore**: Tenant-specific backup capabilities
5. **API Versioning**: Support multiple API versions
6. **Webhooks**: Event notifications per tenant
7. **Custom Models**: Tenant-specific AI models
8. **Data Export**: GDPR compliance with data portability