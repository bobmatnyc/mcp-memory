#!/usr/bin/env python3
"""
Memory Core Wrapper for Backward Compatibility
Wraps MultiTenantMemoryCore to provide single-tenant interface using default user
"""

import asyncio
import json
import logging
import os
from typing import Any, Dict, List, Optional, Union

from dotenv import load_dotenv

from .multi_tenant_memory_core import MultiTenantMemoryCore
from ..models.models import Entity, Memory, MCPToolResult

# Load environment
load_dotenv()

logger = logging.getLogger(__name__)


class MemoryCore:
    """
    Backward-compatible wrapper around MultiTenantMemoryCore
    Uses default user bob@matsuoka.com for all operations
    """

    def __init__(self, database_url: Optional[str] = None, auth_token: Optional[str] = None):
        """Initialize memory core with default user context"""
        # Accept parameters or fall back to environment variables
        self.database_url = database_url or os.getenv('TURSO_URL')
        self.auth_token = auth_token or os.getenv('TURSO_AUTH_TOKEN')

        if not self.database_url or not self.auth_token:
            raise ValueError(
                "Database URL and auth token are required "
                "(pass as parameters or set TURSO_URL and TURSO_AUTH_TOKEN in environment)"
            )

        # Initialize multi-tenant core
        self.core = MultiTenantMemoryCore(self.database_url, self.auth_token)
        self.default_user_email = os.getenv('MCP_DEFAULT_USER_EMAIL', 'bob@matsuoka.com')
        self.default_user_id = None
        self._initialized = False

    async def initialize_database(self) -> bool:
        """Initialize database and ensure default user exists"""
        if self._initialized:
            return True

        try:
            # Initialize database
            success = await self.core.initialize_database()
            if not success:
                return False

            # Ensure default user exists
            user_info = await self.core.get_or_create_user_by_email(self.default_user_email)
            self.default_user_id = user_info["id"]
            logger.info(f"Using default user: {self.default_user_email} (ID: {self.default_user_id})")

            self._initialized = True
            return True

        except Exception as e:
            logger.error(f"Database initialization failed: {e}")
            return False

    async def create_entity(self, **entity_data) -> MCPToolResult:
        """Create entity for default user"""
        try:
            if not self.default_user_id:
                await self.initialize_database()

            entity_id = await self.core.create_entity(self.default_user_id, entity_data)

            if entity_id:
                return MCPToolResult(
                    success=True,
                    data={"entity_id": entity_id},
                    message=f"Entity '{entity_data.get('name')}' created"
                )
            else:
                return MCPToolResult(
                    success=False,
                    error="Failed to create entity"
                )

        except Exception as e:
            logger.error(f"Create entity error: {e}")
            return MCPToolResult(
                success=False,
                error=str(e)
            )

    async def search_entities(self, query: str, **kwargs) -> MCPToolResult:
        """Search entities for default user"""
        try:
            if not self.default_user_id:
                await self.initialize_database()

            result = await self.core.search(
                self.default_user_id,
                query,
                entity_types=kwargs.get('entity_types'),
                limit=kwargs.get('limit', 10)
            )

            return MCPToolResult(
                success=True,
                data=result.get("entities", []),
                message=f"Found {len(result.get('entities', []))} entities"
            )

        except Exception as e:
            logger.error(f"Search entities error: {e}")
            return MCPToolResult(
                success=False,
                error=str(e)
            )

    async def update_entity(self, entity_id: int, updates: Dict) -> MCPToolResult:
        """Update entity for default user"""
        try:
            if not self.default_user_id:
                await self.initialize_database()

            success = await self.core.update_entity(
                self.default_user_id,
                entity_id,
                updates
            )

            if success:
                return MCPToolResult(
                    success=True,
                    message="Entity updated successfully"
                )
            else:
                return MCPToolResult(
                    success=False,
                    error="Failed to update entity"
                )

        except Exception as e:
            logger.error(f"Update entity error: {e}")
            return MCPToolResult(
                success=False,
                error=str(e)
            )

    async def add_memory(self, memory: Memory, tier: str = "MEMORY") -> Optional[Memory]:
        """Add memory for default user"""
        try:
            if not self.default_user_id:
                await self.initialize_database()

            memory_data = {
                "entity_id": memory.entity_id,
                "memory_type": tier,
                "description": memory.title,
                "details": memory.content,
                "importance": memory.importance,
                "tags": memory.tags,
                "metadata": memory.metadata
            }

            memory_id = await self.core.create_memory(self.default_user_id, memory_data)

            if memory_id:
                memory.id = str(memory_id)
                return memory
            else:
                return None

        except Exception as e:
            logger.error(f"Add memory error: {e}")
            return None

    async def search_memories(self, query: str, **kwargs) -> List[Memory]:
        """Search memories for default user"""
        try:
            if not self.default_user_id:
                await self.initialize_database()

            result = await self.core.search(
                self.default_user_id,
                query,
                memory_types=kwargs.get('memory_types'),
                limit=kwargs.get('limit', 10)
            )

            # Convert to Memory objects
            memories = []
            for mem_dict in result.get("memories", []):
                memory = Memory(
                    id=str(mem_dict.get("id")),
                    entity_id=mem_dict.get("entity_id"),
                    memory_type=mem_dict.get("memory_type", "MEMORY"),
                    title=mem_dict.get("description", ""),
                    content=mem_dict.get("details", ""),
                    importance=mem_dict.get("importance", 0.5),
                    tags=mem_dict.get("tags"),
                    metadata=mem_dict.get("metadata"),
                    created_at=mem_dict.get("created_at"),
                    updated_at=mem_dict.get("updated_at")
                )
                memories.append(memory)

            return memories

        except Exception as e:
            logger.error(f"Search memories error: {e}")
            return []

    async def delete_memory(self, memory_id: Union[str, int]) -> bool:
        """Delete memory for default user"""
        try:
            if not self.default_user_id:
                await self.initialize_database()

            return await self.core.delete_memory(
                self.default_user_id,
                int(memory_id) if isinstance(memory_id, str) else memory_id
            )

        except Exception as e:
            logger.error(f"Delete memory error: {e}")
            return False

    async def get_tiered_memories(self, **kwargs) -> Dict[str, List[Memory]]:
        """Get memories organized by tier for default user"""
        try:
            if not self.default_user_id:
                await self.initialize_database()

            # Search all memories
            result = await self.core.search(
                self.default_user_id,
                "",  # Empty query to get all
                limit=kwargs.get('limit_per_tier', 10) * 3
            )

            # Organize by tier
            tiered = {"SYSTEM": [], "LEARNED": [], "MEMORY": []}

            for mem_dict in result.get("memories", []):
                memory = Memory(
                    id=str(mem_dict.get("id")),
                    entity_id=mem_dict.get("entity_id"),
                    memory_type=mem_dict.get("memory_type", "MEMORY"),
                    title=mem_dict.get("description", ""),
                    content=mem_dict.get("details", ""),
                    importance=mem_dict.get("importance", 0.5),
                    tags=mem_dict.get("tags"),
                    metadata=mem_dict.get("metadata"),
                    created_at=mem_dict.get("created_at"),
                    updated_at=mem_dict.get("updated_at")
                )

                tier = memory.memory_type.upper()
                if tier in tiered:
                    tiered[tier].append(memory)
                else:
                    tiered["MEMORY"].append(memory)

            return tiered

        except Exception as e:
            logger.error(f"Get tiered memories error: {e}")
            return {"SYSTEM": [], "LEARNED": [], "MEMORY": []}

    async def get_statistics(self) -> Dict[str, Any]:
        """Get statistics for default user"""
        try:
            if not self.default_user_id:
                await self.initialize_database()

            return await self.core.get_usage_stats(self.default_user_id)

        except Exception as e:
            logger.error(f"Get statistics error: {e}")
            return {}

    async def close(self):
        """Close database connections"""
        await self.core.close()

    async def ping(self) -> bool:
        """Test database connectivity"""
        return await self.core.ping()