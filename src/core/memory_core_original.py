#!/usr/bin/env python3
"""
Core Memory System for EVA
Shared database operations for both MCP stdio server and REST API
"""

import asyncio
import json
import logging
import os
import sys
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, Dict, List, Optional, Union

import libsql_experimental as libsql
from dotenv import load_dotenv

from models.models import (
    Entity,
    MCPToolResult,
    Memory,
    create_privileged_entity,
    validate_entity_type,
    validate_importance,
    validate_memory_type,
)

# Load environment
load_dotenv()

# Setup logging for MCP mode - only use stderr and suppress most logging
os.environ['TF_CPP_MIN_LOG_LEVEL'] = '3'  # Silence TensorFlow
os.environ['TOKENIZERS_PARALLELISM'] = 'false'  # Silence tokenizers warning

# Configure logging to stderr only with minimal output
logging.basicConfig(
    level=logging.CRITICAL,  # Only critical errors
    stream=sys.stderr,       # Always to stderr
    format='%(message)s'     # Simple format
)
logger = logging.getLogger(__name__)
logger.setLevel(logging.CRITICAL)


class ConnectionPool:
    """Simple connection pool for Turso database"""

    def __init__(self, database_url: str, auth_token: str, max_connections: int = 5):
        self.database_url = database_url
        self.auth_token = auth_token
        self.max_connections = max_connections
        self.connections = []
        self.in_use = set()
        self._lock = asyncio.Lock()

    async def get_connection(self):
        """Get a connection from the pool"""
        async with self._lock:
            # Find available connection
            for conn in self.connections:
                if conn not in self.in_use:
                    self.in_use.add(conn)
                    return conn

            # Create new connection if under limit
            if len(self.connections) < self.max_connections:
                try:
                    conn = libsql.connect(
                        database=self.database_url,
                        auth_token=self.auth_token
                    )
                    self.connections.append(conn)
                    self.in_use.add(conn)
                    return conn
                except Exception as e:
                    logger.error(f"Failed to create database connection: {e}")
                    raise

            # Wait for connection to become available (simple approach)
            raise Exception("No database connections available")

    async def return_connection(self, conn):
        """Return connection to pool"""
        async with self._lock:
            if conn in self.in_use:
                self.in_use.remove(conn)

    async def close_all(self):
        """Close all connections"""
        async with self._lock:
            for conn in self.connections:
                try:
                    conn.close()
                except:
                    pass
            self.connections.clear()
            self.in_use.clear()


class MemoryCore:
    """Core memory system with direct database access"""

    def __init__(self, database_url: Optional[str] = None, auth_token: Optional[str] = None):
        # Accept parameters or fall back to environment variables
        self.database_url = database_url or os.getenv('TURSO_URL')
        self.auth_token = auth_token or os.getenv('TURSO_AUTH_TOKEN')

        if not self.database_url or not self.auth_token:
            raise ValueError("Database URL and auth token are required (pass as parameters or set TURSO_URL and TURSO_AUTH_TOKEN in environment)")

        self.connection_pool = ConnectionPool(self.database_url, self.auth_token)
        self._initialized = False

    @asynccontextmanager
    async def get_db_connection(self):
        """Context manager for database connections"""
        conn = None
        try:
            conn = await self.connection_pool.get_connection()
            yield conn
        finally:
            if conn:
                await self.connection_pool.return_connection(conn)

    async def initialize_database(self) -> bool:
        """Initialize database schema if needed"""
        if self._initialized:
            return True

        try:
            async with self.get_db_connection() as conn:
                cursor = conn.cursor()

                # Create entities table (matches existing schema)
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS entities (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL,
                        entity_type TEXT DEFAULT 'person',
                        person_type TEXT DEFAULT NULL,
                        first_name TEXT DEFAULT NULL,
                        last_name TEXT DEFAULT NULL,
                        company TEXT DEFAULT NULL,
                        title TEXT DEFAULT NULL,
                        contact_info TEXT DEFAULT NULL,
                        description TEXT DEFAULT NULL,
                        notes TEXT DEFAULT NULL,
                        tags TEXT DEFAULT NULL,
                        metadata TEXT DEFAULT NULL,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        active BOOLEAN DEFAULT TRUE
                    )
                """)

                # Create memories table (enhanced for MCP)
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS memories (
                        id TEXT PRIMARY KEY,
                        entity_id INTEGER,
                        memory_type TEXT DEFAULT 'interaction',
                        title TEXT NOT NULL,
                        content TEXT NOT NULL,
                        context TEXT DEFAULT NULL,
                        importance REAL DEFAULT 0.5,
                        sentiment REAL DEFAULT NULL,
                        tags TEXT DEFAULT NULL,
                        metadata TEXT DEFAULT NULL,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        expires_at TIMESTAMP DEFAULT NULL,
                        active BOOLEAN DEFAULT TRUE,
                        FOREIGN KEY (entity_id) REFERENCES entities(id)
                    )
                """)

                # Create interactions table (enhanced)
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS interactions (
                        id TEXT PRIMARY KEY,
                        entity_id INTEGER,
                        user_input TEXT NOT NULL,
                        assistant_response TEXT NOT NULL,
                        context_memories TEXT DEFAULT NULL,
                        feedback TEXT DEFAULT NULL,
                        sentiment REAL DEFAULT NULL,
                        tokens_used INTEGER DEFAULT NULL,
                        model_used TEXT DEFAULT NULL,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        metadata TEXT DEFAULT NULL,
                        FOREIGN KEY (entity_id) REFERENCES entities(id)
                    )
                """)

                # Create indexes for performance
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_entities_person_type ON entities(person_type)")
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_entities_active ON entities(active)")
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_entities_entity_type ON entities(entity_type)")
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_memories_entity_id ON memories(entity_id)")
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_memories_type ON memories(memory_type)")
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_memories_active ON memories(active)")
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_interactions_entity_id ON interactions(entity_id)")
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_interactions_created_at ON interactions(created_at)")

                conn.commit()
                self._initialized = True
                pass  # Silent success
                return True

        except Exception as e:
            logger.error(f"Database initialization failed: {e}")
            return False

    async def ensure_privileged_entity(self) -> Optional[Entity]:
        """Ensure privileged entity (Bob/Masa) exists"""
        try:
            async with self.get_db_connection() as conn:
                cursor = conn.cursor()

                # Check if privileged entity exists
                cursor.execute("""
                    SELECT id, name, entity_type, person_type, first_name, last_name,
                           company, title, contact_info, description, notes, tags,
                           metadata, created_at, updated_at, active
                    FROM entities
                    WHERE person_type = 'me' AND active = TRUE
                    LIMIT 1
                """)

                row = cursor.fetchone()
                if row:
                    return Entity(
                        id=row[0], name=row[1], entity_type=row[2], person_type=row[3],
                        first_name=row[4], last_name=row[5], company=row[6], title=row[7],
                        contact_info=row[8], description=row[9], notes=row[10], tags=row[11],
                        metadata=row[12], created_at=row[13], updated_at=row[14], active=row[15]
                    )

                # Create privileged entity if doesn't exist
                privileged_entity = create_privileged_entity()
                created_entity = await self.create_entity_direct(privileged_entity)
                pass  # Silent success
                return created_entity

        except Exception as e:
            logger.error(f"Error ensuring privileged entity: {e}")
            return None

    # ==================== Entity Operations ====================

    async def create_entity_direct(self, entity: Entity) -> Optional[Entity]:
        """Create entity directly from Entity object"""
        try:
            async with self.get_db_connection() as conn:
                cursor = conn.cursor()

                cursor.execute("""
                    INSERT INTO entities (
                        name, entity_type, person_type, first_name, last_name,
                        company, title, contact_info, description, notes, tags,
                        metadata, active
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    entity.name, entity.entity_type, entity.person_type,
                    entity.first_name, entity.last_name, entity.company, entity.title,
                    entity.contact_info, entity.description, entity.notes, entity.tags,
                    entity.metadata, entity.active
                ))

                # Get the created entity
                entity_id = cursor.lastrowid
                conn.commit()

                # Return the created entity with ID
                entity.id = entity_id
                entity.created_at = datetime.now().isoformat()
                entity.updated_at = datetime.now().isoformat()

                pass  # Silent success
                return entity

        except Exception as e:
            logger.error(f"Failed to create entity: {e}")
            return None

    async def create_entity(self, name: str, entity_type: str = "person",
                          person_type: Optional[str] = None, company: Optional[str] = None,
                          title: Optional[str] = None, description: Optional[str] = None,
                          notes: Optional[str] = None, contact_info: Optional[Dict] = None,
                          tags: Optional[List[str]] = None, **kwargs) -> MCPToolResult:
        """Create new entity (MCP interface)"""
        try:
            # Validate inputs
            entity_type = validate_entity_type(entity_type)

            # Create entity object
            entity = Entity(
                name=name,
                entity_type=entity_type,
                person_type=person_type,
                company=company,
                title=title,
                description=description,
                notes=notes,
                contact_info=json.dumps(contact_info) if contact_info else None,
                tags=json.dumps(tags) if tags else None
            )

            created = await self.create_entity_direct(entity)

            if created:
                return MCPToolResult(
                    success=True,
                    data=created.to_dict(),
                    message=f"Entity '{name}' created successfully"
                )
            else:
                return MCPToolResult(
                    success=False,
                    error="Failed to create entity",
                    message="Database operation failed"
                )

        except Exception as e:
            logger.error(f"Entity creation failed: {e}")
            return MCPToolResult(
                success=False,
                error=str(e),
                message="Entity creation failed"
            )

    async def get_entity(self, entity_id: Union[int, str]) -> Optional[Entity]:
        """Get entity by ID"""
        try:
            async with self.get_db_connection() as conn:
                cursor = conn.cursor()

                cursor.execute("""
                    SELECT id, name, entity_type, person_type, first_name, last_name,
                           company, title, contact_info, description, notes, tags,
                           metadata, created_at, updated_at, active
                    FROM entities WHERE id = ? AND active = TRUE
                """, (entity_id,))

                row = cursor.fetchone()
                if row:
                    return Entity(
                        id=row[0], name=row[1], entity_type=row[2], person_type=row[3],
                        first_name=row[4], last_name=row[5], company=row[6], title=row[7],
                        contact_info=row[8], description=row[9], notes=row[10], tags=row[11],
                        metadata=row[12], created_at=row[13], updated_at=row[14], active=row[15]
                    )
                return None

        except Exception as e:
            logger.error(f"Failed to get entity {entity_id}: {e}")
            return None

    async def update_entity(self, entity_id: Union[int, str], updates: Dict[str, Any]) -> MCPToolResult:
        """Update entity fields (MCP interface)"""
        try:
            async with self.get_db_connection() as conn:
                cursor = conn.cursor()

                # Build update query dynamically
                set_clauses = []
                values = []

                for field, value in updates.items():
                    if field not in ['id', 'created_at']:  # Don't allow updating these
                        set_clauses.append(f"{field} = ?")
                        values.append(value)

                if not set_clauses:
                    entity = await self.get_entity(entity_id)
                    return MCPToolResult(
                        success=True,
                        data=entity.to_dict() if entity else None,
                        message="No changes to apply"
                    )

                # Add updated_at
                set_clauses.append("updated_at = CURRENT_TIMESTAMP")
                values.append(entity_id)

                query = f"""
                    UPDATE entities
                    SET {', '.join(set_clauses)}
                    WHERE id = ?
                """

                cursor.execute(query, values)
                conn.commit()

                updated_entity = await self.get_entity(entity_id)

                pass  # Silent success
                return MCPToolResult(
                    success=True,
                    data=updated_entity.to_dict() if updated_entity else None,
                    message=f"Entity {entity_id} updated successfully"
                )

        except Exception as e:
            logger.error(f"Failed to update entity {entity_id}: {e}")
            return MCPToolResult(
                success=False,
                error=str(e),
                message=f"Failed to update entity {entity_id}"
            )

    async def search_entities(self, query: str, entity_type: Optional[str] = None,
                            limit: int = 10) -> MCPToolResult:
        """Search entities by name, description, notes (MCP interface)"""
        try:
            async with self.get_db_connection() as conn:
                cursor = conn.cursor()

                where_clauses = ["active = TRUE"]
                params = []

                # Add text search
                if query:
                    where_clauses.append("""
                        (name LIKE ? OR description LIKE ? OR notes LIKE ? OR company LIKE ?)
                    """)
                    query_param = f"%{query}%"
                    params.extend([query_param, query_param, query_param, query_param])

                # Add entity type filter
                if entity_type:
                    where_clauses.append("entity_type = ?")
                    params.append(entity_type)

                params.append(limit)

                sql = f"""
                    SELECT id, name, entity_type, person_type, first_name, last_name,
                           company, title, contact_info, description, notes, tags,
                           metadata, created_at, updated_at, active
                    FROM entities
                    WHERE {' AND '.join(where_clauses)}
                    ORDER BY
                        CASE WHEN person_type = 'me' THEN 0 ELSE 1 END,
                        updated_at DESC
                    LIMIT ?
                """

                cursor.execute(sql, tuple(params))
                entities = []

                for row in cursor.fetchall():
                    entities.append(Entity(
                        id=row[0], name=row[1], entity_type=row[2], person_type=row[3],
                        first_name=row[4], last_name=row[5], company=row[6], title=row[7],
                        contact_info=row[8], description=row[9], notes=row[10], tags=row[11],
                        metadata=row[12], created_at=row[13], updated_at=row[14], active=row[15]
                    ))

                return MCPToolResult(
                    success=True,
                    data=[entity.to_dict() for entity in entities],
                    message=f"Found {len(entities)} entities"
                )

        except Exception as e:
            logger.error(f"Failed to search entities: {e}")
            return MCPToolResult(
                success=False,
                error=str(e),
                message="Entity search failed"
            )

    # ==================== Memory Operations ====================

    async def add_memory_direct(self, memory: Memory) -> Optional[Memory]:
        """Add memory directly from Memory object"""
        try:
            async with self.get_db_connection() as conn:
                cursor = conn.cursor()

                cursor.execute("""
                    INSERT INTO memories (
                        id, entity_id, memory_type, title, content, context,
                        importance, sentiment, tags, metadata, expires_at, active
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    memory.id, memory.entity_id, memory.memory_type, memory.title,
                    memory.content, memory.context, memory.importance, memory.sentiment,
                    memory.tags, memory.metadata, memory.expires_at, memory.active
                ))

                conn.commit()
                memory.created_at = datetime.now().isoformat()
                memory.updated_at = datetime.now().isoformat()

                pass  # Silent success
                return memory

        except Exception as e:
            logger.error(f"Failed to add memory: {e}")
            return None

    async def add_memory(self, title: str, content: str, memory_type: str = "interaction",
                        entity_id: Optional[Union[int, str]] = None, importance: float = 0.5,
                        tags: Optional[List[str]] = None, metadata: Optional[Dict] = None,
                        **kwargs) -> MCPToolResult:
        """Add new memory (MCP interface)"""
        try:
            # Validate inputs
            memory_type = validate_memory_type(memory_type)
            importance = validate_importance(importance)

            # Generate unique ID
            memory_id = str(uuid.uuid4())

            # Create memory object
            memory = Memory(
                id=memory_id,
                entity_id=entity_id,
                memory_type=memory_type,
                title=title,
                content=content,
                importance=importance,
                tags=json.dumps(tags) if tags else None,
                metadata=json.dumps(metadata) if metadata else None
            )

            added = await self.add_memory_direct(memory)

            if added:
                return MCPToolResult(
                    success=True,
                    data=added.to_dict(),
                    message=f"Memory '{title}' added successfully"
                )
            else:
                return MCPToolResult(
                    success=False,
                    error="Failed to add memory",
                    message="Database operation failed"
                )

        except Exception as e:
            logger.error(f"Memory creation failed: {e}")
            return MCPToolResult(
                success=False,
                error=str(e),
                message="Memory creation failed"
            )

    async def search_memories(self, query: str, memory_type: Optional[str] = None,
                            entity_id: Optional[Union[int, str]] = None,
                            limit: int = 10) -> MCPToolResult:
        """Search memories by content, title (MCP interface)"""
        try:
            async with self.get_db_connection() as conn:
                cursor = conn.cursor()

                where_clauses = ["active = TRUE"]
                params = []

                # Add text search
                if query:
                    where_clauses.append("""
                        (title LIKE ? OR content LIKE ? OR tags LIKE ?)
                    """)
                    query_param = f"%{query}%"
                    params.extend([query_param, query_param, query_param])

                # Add memory type filter
                if memory_type:
                    where_clauses.append("memory_type = ?")
                    params.append(memory_type)

                # Add entity filter
                if entity_id:
                    where_clauses.append("entity_id = ?")
                    params.append(entity_id)

                # Check for expired memories
                where_clauses.append("(expires_at IS NULL OR expires_at > CURRENT_TIMESTAMP)")

                params.append(limit)

                sql = f"""
                    SELECT id, entity_id, memory_type, title, content, context,
                           importance, sentiment, tags, metadata, created_at,
                           updated_at, expires_at, active
                    FROM memories
                    WHERE {' AND '.join(where_clauses)}
                    ORDER BY importance DESC, updated_at DESC
                    LIMIT ?
                """

                cursor.execute(sql, tuple(params))
                memories = []

                for row in cursor.fetchall():
                    memories.append(Memory(
                        id=row[0], entity_id=row[1], memory_type=row[2], title=row[3],
                        content=row[4], context=row[5], importance=row[6], sentiment=row[7],
                        tags=row[8], metadata=row[9], created_at=row[10], updated_at=row[11],
                        expires_at=row[12], active=row[13]
                    ))

                return MCPToolResult(
                    success=True,
                    data=[memory.to_dict() for memory in memories],
                    message=f"Found {len(memories)} memories"
                )

        except Exception as e:
            logger.error(f"Failed to search memories: {e}")
            return MCPToolResult(
                success=False,
                error=str(e),
                message="Memory search failed"
            )

    async def delete_memory(self, memory_id: str) -> MCPToolResult:
        """Delete memory by ID (soft delete)"""
        try:
            async with self.get_db_connection() as conn:
                cursor = conn.cursor()

                # Check if memory exists
                cursor.execute("SELECT id FROM memories WHERE id = ? AND active = TRUE", (memory_id,))
                if not cursor.fetchone():
                    return MCPToolResult(
                        success=False,
                        error="Memory not found",
                        message=f"Memory {memory_id} not found or already deleted"
                    )

                # Soft delete
                cursor.execute("""
                    UPDATE memories
                    SET active = FALSE, updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                """, (memory_id,))

                conn.commit()

                pass  # Silent success
                return MCPToolResult(
                    success=True,
                    message=f"Memory {memory_id} deleted successfully"
                )

        except Exception as e:
            logger.error(f"Failed to delete memory {memory_id}: {e}")
            return MCPToolResult(
                success=False,
                error=str(e),
                message=f"Failed to delete memory {memory_id}"
            )

    async def get_tiered_memories(self, entity_id: Optional[Union[int, str]] = None,
                                  limit: int = 10) -> MCPToolResult:
        """Get memories filtered by tier (SYSTEM, LEARNED, MEMORY)"""
        try:
            async with self.get_db_connection() as conn:
                cursor = conn.cursor()

                where_clauses = ["active = TRUE"]
                params = []

                # Filter by entity if provided
                if entity_id:
                    where_clauses.append("entity_id = ?")
                    params.append(entity_id)

                # Filter by memory tiers (stored in memory_type field)
                where_clauses.append("memory_type IN ('SYSTEM', 'LEARNED', 'MEMORY')")

                # Check for expired memories
                where_clauses.append("(expires_at IS NULL OR expires_at > CURRENT_TIMESTAMP)")

                params.append(limit)

                sql = f"""
                    SELECT id, entity_id, memory_type, title, content, context,
                           importance, sentiment, tags, metadata, created_at,
                           updated_at, expires_at, active
                    FROM memories
                    WHERE {' AND '.join(where_clauses)}
                    ORDER BY
                        CASE memory_type
                            WHEN 'SYSTEM' THEN 1
                            WHEN 'LEARNED' THEN 2
                            WHEN 'MEMORY' THEN 3
                            ELSE 4
                        END,
                        importance DESC,
                        updated_at DESC
                    LIMIT ?
                """

                cursor.execute(sql, tuple(params))

                # Organize memories by tier
                tiered_memories = {
                    'SYSTEM': [],
                    'LEARNED': [],
                    'MEMORY': []
                }

                for row in cursor.fetchall():
                    memory = Memory(
                        id=row[0], entity_id=row[1], memory_type=row[2], title=row[3],
                        content=row[4], context=row[5], importance=row[6], sentiment=row[7],
                        tags=row[8], metadata=row[9], created_at=row[10], updated_at=row[11],
                        expires_at=row[12], active=row[13]
                    )

                    # Add to appropriate tier if it's one of the three tiers
                    if memory.memory_type in tiered_memories:
                        tiered_memories[memory.memory_type].append(memory.to_dict())

                return MCPToolResult(
                    success=True,
                    data=tiered_memories,
                    message=f"Retrieved tiered memories: {len(tiered_memories['SYSTEM'])} SYSTEM, {len(tiered_memories['LEARNED'])} LEARNED, {len(tiered_memories['MEMORY'])} MEMORY"
                )

        except Exception as e:
            logger.error(f"Failed to get tiered memories: {e}")
            return MCPToolResult(
                success=False,
                error=str(e),
                message="Failed to retrieve tiered memories"
            )

    # ==================== Combined Operations ====================

    async def unified_search(self, query: str, entity_types: Optional[List[str]] = None,
                           memory_types: Optional[List[str]] = None, limit: int = 10) -> MCPToolResult:
        """Search across entities and memories"""
        try:
            # Search entities and memories in parallel
            entity_result = await self.search_entities(query, limit=limit//2)
            memory_result = await self.search_memories(query, limit=limit//2)

            results = {
                "entities": entity_result.data if entity_result.success else [],
                "memories": memory_result.data if memory_result.success else [],
                "total_entities": len(entity_result.data) if entity_result.success else 0,
                "total_memories": len(memory_result.data) if memory_result.success else 0
            }

            return MCPToolResult(
                success=True,
                data=results,
                message=f"Found {results['total_entities']} entities and {results['total_memories']} memories"
            )

        except Exception as e:
            logger.error(f"Unified search failed: {e}")
            return MCPToolResult(
                success=False,
                error=str(e),
                message="Unified search failed"
            )

    async def get_statistics(self) -> MCPToolResult:
        """Get database statistics"""
        try:
            async with self.get_db_connection() as conn:
                cursor = conn.cursor()

                # Count entities
                cursor.execute("SELECT COUNT(*) FROM entities WHERE active = TRUE")
                entity_count = cursor.fetchone()[0]

                # Count memories
                cursor.execute("SELECT COUNT(*) FROM memories WHERE active = TRUE")
                memory_count = cursor.fetchone()[0]

                # Count interactions
                cursor.execute("SELECT COUNT(*) FROM interactions")
                interaction_count = cursor.fetchone()[0]

                # Get entity types
                cursor.execute("""
                    SELECT entity_type, COUNT(*)
                    FROM entities
                    WHERE active = TRUE
                    GROUP BY entity_type
                """)
                entity_types = dict(cursor.fetchall())

                # Get memory types
                cursor.execute("""
                    SELECT memory_type, COUNT(*)
                    FROM memories
                    WHERE active = TRUE
                    GROUP BY memory_type
                """)
                memory_types = dict(cursor.fetchall())

                stats = {
                    "total_entities": entity_count,
                    "total_memories": memory_count,
                    "total_interactions": interaction_count,
                    "entity_types": entity_types,
                    "memory_types": memory_types,
                    "database_url": self.database_url,
                    "timestamp": datetime.now().isoformat()
                }

                return MCPToolResult(
                    success=True,
                    data=stats,
                    message="Database statistics retrieved successfully"
                )

        except Exception as e:
            logger.error(f"Failed to get statistics: {e}")
            return MCPToolResult(
                success=False,
                error=str(e),
                message="Failed to retrieve statistics"
            )

    async def get_recent_interactions(self, entity_id: Optional[Union[int, str]] = None,
                                    limit: int = 10) -> MCPToolResult:
        """Get recent interactions"""
        try:
            async with self.get_db_connection() as conn:
                cursor = conn.cursor()

                where_clause = ""
                params = []

                if entity_id:
                    where_clause = "WHERE entity_id = ?"
                    params.append(entity_id)

                params.append(limit)

                sql = f"""
                    SELECT id, entity_id, user_input, assistant_response,
                           context_memories, feedback, sentiment, tokens_used,
                           model_used, created_at, metadata
                    FROM interactions
                    {where_clause}
                    ORDER BY created_at DESC
                    LIMIT ?
                """

                cursor.execute(sql, tuple(params))
                interactions = []

                for row in cursor.fetchall():
                    interactions.append({
                        "id": row[0],
                        "entity_id": row[1],
                        "user_input": row[2],
                        "assistant_response": row[3],
                        "context_memories": row[4],
                        "feedback": row[5],
                        "sentiment": row[6],
                        "tokens_used": row[7],
                        "model_used": row[8],
                        "created_at": row[9],
                        "metadata": row[10]
                    })

                return MCPToolResult(
                    success=True,
                    data=interactions,
                    message=f"Retrieved {len(interactions)} recent interactions"
                )

        except Exception as e:
            logger.error(f"Failed to get recent interactions: {e}")
            return MCPToolResult(
                success=False,
                error=str(e),
                message="Failed to retrieve recent interactions"
            )

    async def close(self):
        """Close all database connections"""
        await self.connection_pool.close_all()
