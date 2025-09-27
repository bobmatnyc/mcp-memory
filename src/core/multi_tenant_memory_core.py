#!/usr/bin/env python3
"""
Multi-Tenant Memory Core
Enhanced memory core with complete tenant isolation and per-user operations
"""

import asyncio
import json
import logging
import os
import uuid
from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Set, Tuple, Union

import libsql_experimental as libsql
from dotenv import load_dotenv

from models.models import Entity, Memory, validate_entity_type, validate_memory_type

# Load environment
load_dotenv()

# Configure logging
logger = logging.getLogger(__name__)


class UserBuffer:
    """Per-user buffer for batch operations"""

    def __init__(self, user_id: str, max_size: int = 100, flush_interval: int = 60):
        self.user_id = user_id
        self.max_size = max_size
        self.flush_interval = flush_interval
        self.buffer: List[Dict[str, Any]] = []
        self.last_flush = datetime.utcnow()
        self._lock = asyncio.Lock()

    async def add(self, operation: Dict[str, Any]) -> bool:
        """Add operation to buffer"""
        async with self._lock:
            self.buffer.append(operation)
            if len(self.buffer) >= self.max_size:
                return True  # Need to flush
            return False

    async def get_and_clear(self) -> List[Dict[str, Any]]:
        """Get all buffered operations and clear buffer"""
        async with self._lock:
            operations = self.buffer.copy()
            self.buffer.clear()
            self.last_flush = datetime.utcnow()
            return operations

    def should_flush(self) -> bool:
        """Check if buffer should be flushed based on time"""
        return (datetime.utcnow() - self.last_flush).seconds >= self.flush_interval


class UserBufferManager:
    """Manages per-user buffers"""

    def __init__(self):
        self._buffers: Dict[str, UserBuffer] = {}
        self._locks: Dict[str, asyncio.Lock] = {}
        self._cleanup_task = None

    async def get_buffer(self, user_id: str) -> UserBuffer:
        """Get or create buffer for user"""
        if user_id not in self._buffers:
            self._buffers[user_id] = UserBuffer(user_id)
            self._locks[user_id] = asyncio.Lock()
        return self._buffers[user_id]

    async def remove_buffer(self, user_id: str):
        """Remove user's buffer"""
        if user_id in self._buffers:
            del self._buffers[user_id]
            del self._locks[user_id]

    async def flush_all(self):
        """Flush all buffers"""
        for buffer in self._buffers.values():
            if buffer.buffer:
                yield buffer.user_id, await buffer.get_and_clear()

    async def start_cleanup_task(self):
        """Start background task to clean up idle buffers"""
        if not self._cleanup_task:
            self._cleanup_task = asyncio.create_task(self._cleanup_loop())

    async def stop_cleanup_task(self):
        """Stop cleanup task"""
        if self._cleanup_task:
            self._cleanup_task.cancel()
            try:
                await self._cleanup_task
            except asyncio.CancelledError:
                pass
            self._cleanup_task = None

    async def _cleanup_loop(self):
        """Periodically clean up idle buffers"""
        while True:
            try:
                await asyncio.sleep(300)  # Check every 5 minutes
                now = datetime.utcnow()
                to_remove = []

                for user_id, buffer in self._buffers.items():
                    # Remove buffers idle for more than 1 hour
                    if (now - buffer.last_flush).seconds > 3600 and not buffer.buffer:
                        to_remove.append(user_id)

                for user_id in to_remove:
                    await self.remove_buffer(user_id)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Cleanup loop error: {e}")


class MultiTenantMemoryCore:
    """Core memory system with multi-tenant support"""

    def __init__(self, database_url: str, auth_token: str, connection_pool_size: int = 10):
        self.database_url = database_url
        self.auth_token = auth_token
        self.connection_pool_size = connection_pool_size
        self.connections = []
        self.available_connections = asyncio.Queue(maxsize=connection_pool_size)
        self.buffer_manager = UserBufferManager()
        self.event_subscribers: Dict[str, Set] = defaultdict(set)
        self.event_queues: Dict[str, asyncio.Queue] = {}
        self._initialized = False

    async def initialize(self):
        """Initialize database connections and tables"""
        if self._initialized:
            return

        try:
            # Create connection pool
            for _ in range(self.connection_pool_size):
                conn = libsql.connect(
                    database=self.database_url,
                    auth_token=self.auth_token
                )
                self.connections.append(conn)
                await self.available_connections.put(conn)

            # Ensure tables exist with user_id columns
            await self._ensure_tables()

            # Start buffer cleanup task
            await self.buffer_manager.start_cleanup_task()

            self._initialized = True
            logger.info("Multi-tenant memory core initialized")

        except Exception as e:
            logger.error(f"Failed to initialize: {e}")
            raise

    async def close(self):
        """Close all connections and cleanup"""
        # Stop buffer cleanup
        await self.buffer_manager.stop_cleanup_task()

        # Flush all buffers
        async for user_id, operations in self.buffer_manager.flush_all():
            try:
                await self._process_buffer(user_id, operations)
            except Exception as e:
                logger.error(f"Failed to flush buffer for {user_id}: {e}")

        # Close database connections
        for conn in self.connections:
            try:
                conn.close()
            except:
                pass

        self.connections.clear()
        self._initialized = False

    @asynccontextmanager
    async def get_connection(self):
        """Get a database connection from the pool"""
        conn = await self.available_connections.get()
        try:
            yield conn
        finally:
            await self.available_connections.put(conn)

    async def _ensure_tables(self):
        """Ensure all tables exist with multi-tenant support"""
        async with self.get_connection() as conn:
            cursor = conn.cursor()

            # Users table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS users (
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
                )
            """)

            # API keys table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS api_keys (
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
                )
            """)

            # Entities table with user_id
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS entities (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    entity_type TEXT DEFAULT 'person',
                    person_type TEXT,
                    first_name TEXT,
                    last_name TEXT,
                    company TEXT,
                    title TEXT,
                    contact_info JSON,
                    description TEXT,
                    notes TEXT,
                    tags JSON,
                    metadata JSON,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    active BOOLEAN DEFAULT TRUE,
                    UNIQUE(user_id, name)
                )
            """)

            # Memories table with user_id
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    entity_id INTEGER,
                    memory_type TEXT DEFAULT 'MEMORY',
                    description TEXT NOT NULL,
                    details TEXT,
                    importance REAL DEFAULT 0.5,
                    context TEXT,
                    tags JSON,
                    metadata JSON,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (entity_id) REFERENCES entities(id)
                )
            """)

            # Interactions table with user_id
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS interactions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    session_id TEXT,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                    user_message TEXT,
                    assistant_response TEXT,
                    context TEXT,
                    metadata JSON
                )
            """)

            # Learned patterns table with user_id
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS learned_patterns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    pattern TEXT NOT NULL,
                    response_template TEXT,
                    confidence REAL DEFAULT 0.5,
                    usage_count INTEGER DEFAULT 0,
                    last_used DATETIME,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    is_active BOOLEAN DEFAULT TRUE
                )
            """)

            # Usage metrics table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS usage_metrics (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    endpoint TEXT NOT NULL,
                    method TEXT NOT NULL,
                    tokens_used INTEGER DEFAULT 0,
                    response_time_ms INTEGER,
                    status_code INTEGER,
                    error_message TEXT,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                    metadata JSON
                )
            """)

            # Create indexes for performance
            indexes = [
                "CREATE INDEX IF NOT EXISTS idx_entities_user_id ON entities(user_id)",
                "CREATE INDEX IF NOT EXISTS idx_entities_user_type ON entities(user_id, entity_type)",
                "CREATE INDEX IF NOT EXISTS idx_memories_user_id ON memories(user_id)",
                "CREATE INDEX IF NOT EXISTS idx_memories_user_entity ON memories(user_id, entity_id)",
                "CREATE INDEX IF NOT EXISTS idx_interactions_user_id ON interactions(user_id)",
                "CREATE INDEX IF NOT EXISTS idx_learned_patterns_user_id ON learned_patterns(user_id)",
                "CREATE INDEX IF NOT EXISTS idx_usage_user_time ON usage_metrics(user_id, timestamp)",
                "CREATE INDEX IF NOT EXISTS idx_api_keys_hash ON api_keys(key_hash)"
            ]

            for index in indexes:
                cursor.execute(index)

            conn.commit()

    async def ping(self) -> bool:
        """Test database connectivity"""
        try:
            async with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT 1")
                return True
        except Exception as e:
            logger.error(f"Ping failed: {e}")
            return False

    # User management operations
    async def get_or_create_user_by_email(self, email: str, name: Optional[str] = None) -> Dict[str, Any]:
        """Get existing user or create new user by email"""
        async with self.get_connection() as conn:
            cursor = conn.cursor()

            # Try to get existing user
            cursor.execute("SELECT * FROM users WHERE email = ?", [email])
            row = cursor.fetchone()

            if row:
                # User exists, return their info
                columns = [desc[0] for desc in cursor.description]
                user_dict = dict(zip(columns, row))
                return user_dict

            # Create new user
            user_id = str(uuid.uuid4())
            import hashlib
            import secrets

            # Generate API key
            api_key = f"mcp_sk_{secrets.token_urlsafe(32)}"
            api_key_hash = hashlib.sha256(api_key.encode()).hexdigest()

            cursor.execute("""
                INSERT INTO users (id, email, name, api_key_hash, created_at, updated_at)
                VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """, [user_id, email, name or email.split('@')[0], api_key_hash])

            conn.commit()

            return {
                "id": user_id,
                "email": email,
                "name": name or email.split('@')[0],
                "api_key": api_key,  # Only returned on creation
                "created_at": datetime.utcnow().isoformat(),
                "is_active": True
            }

    async def get_user_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        """Get user by email"""
        async with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM users WHERE email = ?", [email])
            row = cursor.fetchone()

            if not row:
                return None

            columns = [desc[0] for desc in cursor.description]
            return dict(zip(columns, row))

    async def get_user_by_id(self, user_id: str) -> Optional[Dict[str, Any]]:
        """Get user by ID"""
        async with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM users WHERE id = ?", [user_id])
            row = cursor.fetchone()

            if not row:
                return None

            columns = [desc[0] for desc in cursor.description]
            return dict(zip(columns, row))

    async def verify_api_key(self, api_key: str) -> Optional[str]:
        """Verify API key and return user_id if valid"""
        import hashlib
        api_key_hash = hashlib.sha256(api_key.encode()).hexdigest()

        async with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT user_id FROM api_keys
                WHERE key_hash = ? AND is_active = TRUE
                AND (expires_at IS NULL OR expires_at > CURRENT_TIMESTAMP)
            """, [api_key_hash])

            row = cursor.fetchone()
            if row:
                # Update last_used_at
                cursor.execute(
                    "UPDATE api_keys SET last_used_at = CURRENT_TIMESTAMP WHERE key_hash = ?",
                    [api_key_hash]
                )
                conn.commit()
                return row[0]  # user_id

            # Also check users table for backward compatibility
            cursor.execute("SELECT id FROM users WHERE api_key_hash = ? AND is_active = TRUE", [api_key_hash])
            row = cursor.fetchone()
            return row[0] if row else None

    # Entity operations
    async def create_entity(self, user_id: str, entity_data: Dict[str, Any]) -> int:
        """Create a new entity for the user"""
        async with self.get_connection() as conn:
            cursor = conn.cursor()

            # Validate entity type
            entity_type = entity_data.get("entity_type", "person")
            validate_entity_type(entity_type)

            # Prepare query
            columns = ["user_id"] + list(entity_data.keys())
            values = [user_id] + list(entity_data.values())
            placeholders = ",".join(["?" for _ in values])
            column_str = ",".join(columns)

            query = f"INSERT INTO entities ({column_str}) VALUES ({placeholders})"

            # Execute
            cursor.execute(query, values)
            conn.commit()

            entity_id = cursor.lastrowid

            # Publish event
            await self._publish_event(user_id, {
                "type": "entity_created",
                "entity_id": entity_id,
                "timestamp": datetime.utcnow().isoformat()
            })

            return entity_id

    async def get_entities(
        self,
        user_id: str,
        entity_type: Optional[str] = None,
        active_only: bool = True,
        limit: int = 100,
        offset: int = 0
    ) -> List[Dict[str, Any]]:
        """Get entities for the user"""
        async with self.get_connection() as conn:
            cursor = conn.cursor()

            query = "SELECT * FROM entities WHERE user_id = ?"
            params = [user_id]

            if entity_type:
                query += " AND entity_type = ?"
                params.append(entity_type)

            if active_only:
                query += " AND active = 1"

            query += " ORDER BY updated_at DESC LIMIT ? OFFSET ?"
            params.extend([limit, offset])

            cursor.execute(query, params)
            rows = cursor.fetchall()

            # Convert to dictionaries
            columns = [desc[0] for desc in cursor.description]
            return [dict(zip(columns, row)) for row in rows]

    async def get_entity(self, user_id: str, entity_id: int) -> Optional[Dict[str, Any]]:
        """Get a specific entity"""
        async with self.get_connection() as conn:
            cursor = conn.cursor()

            cursor.execute(
                "SELECT * FROM entities WHERE id = ? AND user_id = ?",
                [entity_id, user_id]
            )
            row = cursor.fetchone()

            if row:
                columns = [desc[0] for desc in cursor.description]
                return dict(zip(columns, row))
            return None

    async def update_entity(
        self,
        user_id: str,
        entity_id: int,
        updates: Dict[str, Any]
    ) -> bool:
        """Update an entity"""
        if not updates:
            return False

        async with self.get_connection() as conn:
            cursor = conn.cursor()

            # Build update query
            set_clauses = [f"{key} = ?" for key in updates.keys()]
            set_clause = ", ".join(set_clauses)
            values = list(updates.values()) + [datetime.utcnow().isoformat(), entity_id, user_id]

            query = f"""
                UPDATE entities
                SET {set_clause}, updated_at = ?
                WHERE id = ? AND user_id = ?
            """

            cursor.execute(query, values)
            conn.commit()

            success = cursor.rowcount > 0

            if success:
                # Publish event
                await self._publish_event(user_id, {
                    "type": "entity_updated",
                    "entity_id": entity_id,
                    "timestamp": datetime.utcnow().isoformat()
                })

            return success

    async def delete_entity(self, user_id: str, entity_id: int) -> bool:
        """Soft delete an entity"""
        return await self.update_entity(user_id, entity_id, {"active": False})

    # Memory operations
    async def create_memory(self, user_id: str, memory_data: Dict[str, Any]) -> int:
        """Create a new memory for the user"""
        async with self.get_connection() as conn:
            cursor = conn.cursor()

            # Validate memory type
            memory_type = memory_data.get("memory_type", "MEMORY")
            validate_memory_type(memory_type)

            # Validate entity ownership if entity_id provided
            entity_id = memory_data.get("entity_id")
            if entity_id:
                entity = await self.get_entity(user_id, entity_id)
                if not entity:
                    raise ValueError(f"Entity {entity_id} not found for user")

            # Prepare query
            columns = ["user_id"] + list(memory_data.keys())
            values = [user_id] + list(memory_data.values())
            placeholders = ",".join(["?" for _ in values])
            column_str = ",".join(columns)

            query = f"INSERT INTO memories ({column_str}) VALUES ({placeholders})"

            # Execute
            cursor.execute(query, values)
            conn.commit()

            memory_id = cursor.lastrowid

            # Publish event
            await self._publish_event(user_id, {
                "type": "memory_created",
                "memory_id": memory_id,
                "timestamp": datetime.utcnow().isoformat()
            })

            return memory_id

    async def get_memories(
        self,
        user_id: str,
        entity_id: Optional[int] = None,
        memory_type: Optional[str] = None,
        min_importance: Optional[float] = None,
        limit: int = 100,
        offset: int = 0
    ) -> List[Dict[str, Any]]:
        """Get memories for the user"""
        async with self.get_connection() as conn:
            cursor = conn.cursor()

            query = "SELECT * FROM memories WHERE user_id = ?"
            params = [user_id]

            if entity_id:
                query += " AND entity_id = ?"
                params.append(entity_id)

            if memory_type:
                query += " AND memory_type = ?"
                params.append(memory_type)

            if min_importance is not None:
                query += " AND importance >= ?"
                params.append(min_importance)

            query += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
            params.extend([limit, offset])

            cursor.execute(query, params)
            rows = cursor.fetchall()

            # Convert to dictionaries
            columns = [desc[0] for desc in cursor.description]
            return [dict(zip(columns, row)) for row in rows]

    async def get_memory(self, user_id: str, memory_id: int) -> Optional[Dict[str, Any]]:
        """Get a specific memory"""
        async with self.get_connection() as conn:
            cursor = conn.cursor()

            cursor.execute(
                "SELECT * FROM memories WHERE id = ? AND user_id = ?",
                [memory_id, user_id]
            )
            row = cursor.fetchone()

            if row:
                columns = [desc[0] for desc in cursor.description]
                return dict(zip(columns, row))
            return None

    async def update_memory(
        self,
        user_id: str,
        memory_id: int,
        updates: Dict[str, Any]
    ) -> bool:
        """Update a memory"""
        if not updates:
            return False

        async with self.get_connection() as conn:
            cursor = conn.cursor()

            # Build update query
            set_clauses = [f"{key} = ?" for key in updates.keys()]
            set_clause = ", ".join(set_clauses)
            values = list(updates.values()) + [datetime.utcnow().isoformat(), memory_id, user_id]

            query = f"""
                UPDATE memories
                SET {set_clause}, updated_at = ?
                WHERE id = ? AND user_id = ?
            """

            cursor.execute(query, values)
            conn.commit()

            success = cursor.rowcount > 0

            if success:
                # Publish event
                await self._publish_event(user_id, {
                    "type": "memory_updated",
                    "memory_id": memory_id,
                    "timestamp": datetime.utcnow().isoformat()
                })

            return success

    async def delete_memory(self, user_id: str, memory_id: int) -> bool:
        """Delete a memory"""
        async with self.get_connection() as conn:
            cursor = conn.cursor()

            cursor.execute(
                "DELETE FROM memories WHERE id = ? AND user_id = ?",
                [memory_id, user_id]
            )
            conn.commit()

            success = cursor.rowcount > 0

            if success:
                # Publish event
                await self._publish_event(user_id, {
                    "type": "memory_deleted",
                    "memory_id": memory_id,
                    "timestamp": datetime.utcnow().isoformat()
                })

            return success

    # Search operations
    async def search(
        self,
        user_id: str,
        query: str,
        entity_types: Optional[List[str]] = None,
        memory_types: Optional[List[str]] = None,
        limit: int = 10,
        offset: int = 0
    ) -> Dict[str, Any]:
        """Search across entities and memories"""
        results = {
            "entities": [],
            "memories": [],
            "total": 0
        }

        async with self.get_connection() as conn:
            cursor = conn.cursor()

            # Search entities
            entity_query = """
                SELECT * FROM entities
                WHERE user_id = ? AND active = 1
                AND (name LIKE ? OR description LIKE ? OR notes LIKE ?)
            """
            params = [user_id, f"%{query}%", f"%{query}%", f"%{query}%"]

            if entity_types:
                placeholders = ",".join(["?" for _ in entity_types])
                entity_query += f" AND entity_type IN ({placeholders})"
                params.extend(entity_types)

            entity_query += " LIMIT ? OFFSET ?"
            params.extend([limit, offset])

            cursor.execute(entity_query, params)
            entity_rows = cursor.fetchall()
            columns = [desc[0] for desc in cursor.description]
            results["entities"] = [dict(zip(columns, row)) for row in entity_rows]

            # Search memories
            memory_query = """
                SELECT * FROM memories
                WHERE user_id = ?
                AND (description LIKE ? OR details LIKE ? OR context LIKE ?)
            """
            params = [user_id, f"%{query}%", f"%{query}%", f"%{query}%"]

            if memory_types:
                placeholders = ",".join(["?" for _ in memory_types])
                memory_query += f" AND memory_type IN ({placeholders})"
                params.extend(memory_types)

            memory_query += " LIMIT ? OFFSET ?"
            params.extend([limit, offset])

            cursor.execute(memory_query, params)
            memory_rows = cursor.fetchall()
            columns = [desc[0] for desc in cursor.description]
            results["memories"] = [dict(zip(columns, row)) for row in memory_rows]

            results["total"] = len(results["entities"]) + len(results["memories"])

        return results

    # Batch operations
    async def execute_batch(
        self,
        user_id: str,
        operations: List[Dict[str, Any]],
        transaction: bool = True
    ) -> List[Dict[str, Any]]:
        """Execute batch operations"""
        results = []

        async with self.get_connection() as conn:
            cursor = conn.cursor()

            if transaction:
                cursor.execute("BEGIN")

            try:
                for op in operations:
                    op_type = op.get("type")
                    data = op.get("data", {})

                    try:
                        if op_type == "create_entity":
                            entity_id = await self.create_entity(user_id, data)
                            results.append({"success": True, "entity_id": entity_id})

                        elif op_type == "create_memory":
                            memory_id = await self.create_memory(user_id, data)
                            results.append({"success": True, "memory_id": memory_id})

                        elif op_type == "update_entity":
                            entity_id = op.get("entity_id")
                            success = await self.update_entity(user_id, entity_id, data)
                            results.append({"success": success})

                        elif op_type == "update_memory":
                            memory_id = op.get("memory_id")
                            success = await self.update_memory(user_id, memory_id, data)
                            results.append({"success": success})

                        else:
                            results.append({"success": False, "error": f"Unknown operation: {op_type}"})

                    except Exception as e:
                        results.append({"success": False, "error": str(e)})
                        if transaction:
                            raise

                if transaction:
                    cursor.execute("COMMIT")

            except Exception as e:
                if transaction:
                    cursor.execute("ROLLBACK")
                raise

        return results

    # Buffer operations
    async def add_to_buffer(self, user_id: str, operation: Dict[str, Any]) -> bool:
        """Add operation to user's buffer"""
        buffer = await self.buffer_manager.get_buffer(user_id)
        should_flush = await buffer.add(operation)

        if should_flush:
            operations = await buffer.get_and_clear()
            await self._process_buffer(user_id, operations)

        return True

    async def flush_buffer(self, user_id: str):
        """Manually flush user's buffer"""
        buffer = await self.buffer_manager.get_buffer(user_id)
        operations = await buffer.get_and_clear()
        if operations:
            await self._process_buffer(user_id, operations)

    async def _process_buffer(self, user_id: str, operations: List[Dict[str, Any]]):
        """Process buffered operations"""
        try:
            await self.execute_batch(user_id, operations, transaction=True)
        except Exception as e:
            logger.error(f"Failed to process buffer for {user_id}: {e}")
            # Could implement retry logic or dead letter queue here

    # Event management
    async def subscribe_to_events(self, user_id: str, events: List[str], websocket):
        """Subscribe to specific events"""
        for event in events:
            key = f"{user_id}:{event}"
            self.event_subscribers[key].add(websocket)

    async def unsubscribe_from_events(self, user_id: str, events: List[str], websocket):
        """Unsubscribe from events"""
        for event in events:
            key = f"{user_id}:{event}"
            self.event_subscribers[key].discard(websocket)

    async def create_event_queue(self, user_id: str) -> asyncio.Queue:
        """Create an event queue for SSE streaming"""
        if user_id not in self.event_queues:
            self.event_queues[user_id] = asyncio.Queue()
        return self.event_queues[user_id]

    async def _publish_event(self, user_id: str, event: Dict[str, Any]):
        """Publish event to subscribers"""
        # WebSocket subscribers
        event_type = event.get("type")
        key = f"{user_id}:{event_type}"

        for ws in self.event_subscribers.get(key, set()).copy():
            try:
                await ws.send_json(event)
            except Exception:
                # Remove dead connections
                self.event_subscribers[key].discard(ws)

        # SSE queue
        if user_id in self.event_queues:
            try:
                self.event_queues[user_id].put_nowait(event)
            except asyncio.QueueFull:
                # Drop oldest event
                try:
                    self.event_queues[user_id].get_nowait()
                    self.event_queues[user_id].put_nowait(event)
                except:
                    pass

    # Usage statistics
    async def get_usage_stats(self, user_id: str, period: str = "month") -> Dict[str, Any]:
        """Get usage statistics for a user"""
        async with self.get_connection() as conn:
            cursor = conn.cursor()

            # Calculate date range
            now = datetime.utcnow()
            if period == "day":
                start_date = now - timedelta(days=1)
            elif period == "week":
                start_date = now - timedelta(weeks=1)
            elif period == "month":
                start_date = now - timedelta(days=30)
            else:  # year
                start_date = now - timedelta(days=365)

            # Get API call stats
            cursor.execute("""
                SELECT COUNT(*) as api_calls, SUM(tokens_used) as tokens
                FROM usage_metrics
                WHERE user_id = ? AND timestamp >= ?
            """, [user_id, start_date])
            usage_row = cursor.fetchone()

            # Get entity count
            cursor.execute("""
                SELECT COUNT(*) FROM entities
                WHERE user_id = ? AND active = 1
            """, [user_id])
            entity_count = cursor.fetchone()[0]

            # Get memory count
            cursor.execute("""
                SELECT COUNT(*) FROM memories
                WHERE user_id = ?
            """, [user_id])
            memory_count = cursor.fetchone()[0]

            # Calculate approximate storage
            cursor.execute("""
                SELECT
                    (SELECT COUNT(*) * 1024 FROM entities WHERE user_id = ?) +
                    (SELECT COUNT(*) * 512 FROM memories WHERE user_id = ?) +
                    (SELECT COUNT(*) * 256 FROM interactions WHERE user_id = ?)
                as storage_bytes
            """, [user_id, user_id, user_id])
            storage = cursor.fetchone()[0] or 0

            return {
                "user_id": user_id,
                "period": period,
                "api_calls": usage_row[0] or 0,
                "entities_count": entity_count,
                "memories_count": memory_count,
                "storage_bytes": storage,
                "tokens_used": usage_row[1] or 0
            }

    # Data export/import
    async def export_user_data(self, user_id: str, format: str = "json") -> bytes:
        """Export all user data for GDPR compliance"""
        data = {
            "user_id": user_id,
            "export_date": datetime.utcnow().isoformat(),
            "entities": await self.get_entities(user_id, active_only=False, limit=100000),
            "memories": await self.get_memories(user_id, limit=100000),
            "interactions": [],
            "learned_patterns": []
        }

        async with self.get_connection() as conn:
            cursor = conn.cursor()

            # Get interactions
            cursor.execute(
                "SELECT * FROM interactions WHERE user_id = ? ORDER BY timestamp DESC",
                [user_id]
            )
            rows = cursor.fetchall()
            columns = [desc[0] for desc in cursor.description]
            data["interactions"] = [dict(zip(columns, row)) for row in rows]

            # Get learned patterns
            cursor.execute(
                "SELECT * FROM learned_patterns WHERE user_id = ?",
                [user_id]
            )
            rows = cursor.fetchall()
            columns = [desc[0] for desc in cursor.description]
            data["learned_patterns"] = [dict(zip(columns, row)) for row in rows]

        if format == "json":
            return json.dumps(data, indent=2, default=str).encode("utf-8")

        # Add other formats (CSV, SQLite) as needed
        raise ValueError(f"Unsupported export format: {format}")

    async def import_user_data(self, user_id: str, data: bytes) -> Dict[str, Any]:
        """Import user data from export"""
        try:
            import_data = json.loads(data.decode("utf-8"))

            # Validate it's for the correct user
            if import_data.get("user_id") != user_id:
                raise ValueError("Data belongs to different user")

            stats = {
                "entities_imported": 0,
                "memories_imported": 0,
                "interactions_imported": 0,
                "learned_patterns_imported": 0
            }

            # Import entities
            for entity in import_data.get("entities", []):
                entity.pop("id", None)  # Remove old ID
                entity.pop("user_id", None)  # Will be set by create_entity
                await self.create_entity(user_id, entity)
                stats["entities_imported"] += 1

            # Import memories
            for memory in import_data.get("memories", []):
                memory.pop("id", None)
                memory.pop("user_id", None)
                await self.create_memory(user_id, memory)
                stats["memories_imported"] += 1

            # Import interactions and patterns would follow similar pattern

            return stats

        except Exception as e:
            logger.error(f"Import failed for {user_id}: {e}")
            raise

    # Metrics for monitoring
    async def get_metrics(self) -> str:
        """Get Prometheus-style metrics"""
        metrics = []

        async with self.get_connection() as conn:
            cursor = conn.cursor()

            # Total users
            cursor.execute("SELECT COUNT(DISTINCT user_id) FROM entities")
            total_users = cursor.fetchone()[0]
            metrics.append(f"memory_service_total_users {total_users}")

            # Total entities
            cursor.execute("SELECT COUNT(*) FROM entities WHERE active = 1")
            total_entities = cursor.fetchone()[0]
            metrics.append(f"memory_service_total_entities {total_entities}")

            # Total memories
            cursor.execute("SELECT COUNT(*) FROM memories")
            total_memories = cursor.fetchone()[0]
            metrics.append(f"memory_service_total_memories {total_memories}")

            # Connection pool status
            available = self.available_connections.qsize()
            in_use = self.connection_pool_size - available
            metrics.append(f"memory_service_db_connections_available {available}")
            metrics.append(f"memory_service_db_connections_in_use {in_use}")

            # Buffer status
            total_buffers = len(self.buffer_manager._buffers)
            metrics.append(f"memory_service_active_buffers {total_buffers}")

        return "\n".join(metrics)