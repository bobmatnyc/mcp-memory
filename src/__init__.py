"""
Memory Service - A standalone 3-tier memory system for AI assistants

This package provides:
- 3-tier memory architecture (SYSTEM, LEARNED, MEMORY)
- Entity and relationship management
- MCP server for AI assistant integration
- Flexible database backend (Turso/SQLite)

Quick Start:
    from memory_service import MemoryCore, Entity, Memory

    # Initialize memory core
    core = MemoryCore(database_url, auth_token)
    await core.initialize_database()

    # Create an entity
    entity = Entity(name="John Doe", entity_type="person")
    await core.create_entity(entity)

    # Add a memory
    memory = Memory(
        title="Meeting notes",
        content="Discussed project timeline",
        memory_type="interaction"
    )
    await core.add_memory(memory, tier="MEMORY")
"""

from .core.memory_core import MemoryCore, ConnectionPool
from .models.models import (
    Entity,
    Memory,
    Interaction,
    EntityType,
    PersonType,
    MemoryType,
    validate_entity_type,
    validate_person_type,
    validate_memory_type,
    validate_importance,
    validate_sentiment,
    create_memory_from_interaction,
    parse_json_safely
)
from .mcp.server import MCPServer

__version__ = "1.0.0"

__all__ = [
    # Core
    'MemoryCore',
    'ConnectionPool',

    # Models
    'Entity',
    'Memory',
    'Interaction',
    'EntityType',
    'PersonType',
    'MemoryType',

    # Validators
    'validate_entity_type',
    'validate_person_type',
    'validate_memory_type',
    'validate_importance',
    'validate_sentiment',

    # Helpers
    'create_memory_from_interaction',
    'parse_json_safely',

    # Server
    'MCPServer',
]