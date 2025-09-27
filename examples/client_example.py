#!/usr/bin/env python3
"""
Example client for Memory Service
Demonstrates how to use the memory service as a Python library
"""

import asyncio
import os
from datetime import datetime
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Import from the memory service
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.core.memory_core import MemoryCore
from src.models.models import EntityType, PersonType, MemoryType


async def main():
    """Example usage of the Memory Service"""

    # Initialize the memory core with Turso credentials
    database_url = os.getenv('TURSO_URL')
    auth_token = os.getenv('TURSO_AUTH_TOKEN')

    if not database_url or not auth_token:
        print("Error: Please set TURSO_URL and TURSO_AUTH_TOKEN environment variables")
        return

    print("Initializing Memory Service...")
    memory_core = MemoryCore(database_url, auth_token)

    # Initialize database
    success = await memory_core.initialize_database()
    if not success:
        print("Failed to initialize database")
        return

    print("✓ Database initialized\n")

    # 1. Create entities
    print("1. Creating Entities")
    print("-" * 40)

    # Create a person entity
    john = await memory_core.create_entity(
        name="John Doe",
        entity_type=EntityType.PERSON.value,
        person_type=PersonType.COLLEAGUE.value,
        company="Acme Corp",
        title="Senior Engineer",
        contact_info={"email": "john@acme.com", "phone": "555-1234"},
        tags=["engineering", "python", "ai"],
        description="Senior engineer working on AI projects"
    )
    print(f"Created person: {john.get('name')} (ID: {john.get('entity_id')})")

    # Create a project entity
    project = await memory_core.create_entity(
        name="Memory Service Project",
        entity_type=EntityType.PROJECT.value,
        description="Standalone MCP memory service for AI assistants",
        tags=["mcp", "memory", "ai", "turso"],
        metadata={"status": "active", "priority": "high"}
    )
    print(f"Created project: {project.get('name')} (ID: {project.get('entity_id')})")

    # 2. Add memories
    print("\n2. Adding Memories")
    print("-" * 40)

    # Add a professional memory
    meeting_memory = await memory_core.add_memory(
        title="Project Kickoff Meeting",
        content="Discussed the architecture for the memory service. John suggested using a 3-tier system.",
        memory_type=MemoryType.PROFESSIONAL.value,
        entity_id=john.get('entity_id'),
        importance=0.8,
        tags=["meeting", "architecture", "planning"]
    )
    print(f"Added memory: {meeting_memory.get('title')}")

    # Add a technical memory
    tech_memory = await memory_core.add_memory(
        title="MCP Protocol Implementation",
        content="MCP uses JSON-RPC 2.0 over stdio for communication with AI assistants",
        memory_type=MemoryType.TECHNICAL.value,
        importance=0.9,
        tags=["mcp", "protocol", "json-rpc"]
    )
    print(f"Added memory: {tech_memory.get('title')}")

    # Add a system memory (immutable principle)
    system_memory = await memory_core.add_memory(
        title="Core Principle",
        content="The memory service must maintain data integrity and never lose user data",
        memory_type=MemoryType.SYSTEM.value,
        importance=1.0,
        tags=["principle", "system", "immutable"],
        metadata={"immutable": True}
    )
    print(f"Added system memory: {system_memory.get('title')}")

    # 3. Store an interaction
    print("\n3. Storing Interaction")
    print("-" * 40)

    interaction = await memory_core.store_interaction(
        user_prompt="Tell me about the memory service project",
        assistant_response="The Memory Service Project is a standalone MCP service that provides a 3-tier memory system for AI assistants...",
        entity_id=project.get('entity_id'),
        metadata={"model": "claude-3", "tokens_used": 150}
    )
    print(f"Stored interaction: {interaction.get('interaction_id')}")

    # 4. Search memories
    print("\n4. Searching Memories")
    print("-" * 40)

    # Search for architecture-related memories
    search_results = await memory_core.search_memories(
        query="architecture",
        limit=5
    )
    print(f"Search for 'architecture': {search_results.get('count')} results")
    for memory in search_results.get('memories', []):
        print(f"  - {memory.get('title')}: {memory.get('content')[:100]}...")

    # 5. Get tiered memories
    print("\n5. Retrieving Memories by Tier")
    print("-" * 40)

    # Get system memories
    system_memories = await memory_core.get_tiered_memories(
        tier="SYSTEM",
        limit=5
    )
    print(f"System memories: {system_memories.get('count')} found")
    for memory in system_memories.get('memories', []):
        print(f"  - {memory.get('title')}")

    # 6. Search entities
    print("\n6. Searching Entities")
    print("-" * 40)

    entity_results = await memory_core.search_entities(
        query="john",
        entity_type=EntityType.PERSON.value
    )
    print(f"Search for 'john': {entity_results.get('count')} results")
    for entity in entity_results.get('entities', []):
        print(f"  - {entity.get('name')} ({entity.get('entity_type')})")

    # 7. Unified search
    print("\n7. Unified Search (Entities + Memories)")
    print("-" * 40)

    unified_results = await memory_core.unified_search(
        query="project",
        limit=10
    )
    print(f"Unified search for 'project':")
    print(f"  - Entities: {len(unified_results.get('entities', []))}")
    print(f"  - Memories: {len(unified_results.get('memories', []))}")
    print(f"  - Interactions: {len(unified_results.get('interactions', []))}")

    # 8. Get statistics
    print("\n8. Database Statistics")
    print("-" * 40)

    stats = await memory_core.get_statistics()
    print("Database statistics:")
    for key, value in stats.items():
        if isinstance(value, dict):
            print(f"  {key}:")
            for k, v in value.items():
                print(f"    - {k}: {v}")
        else:
            print(f"  - {key}: {value}")

    # 9. Get recent interactions
    print("\n9. Recent Interactions")
    print("-" * 40)

    recent = await memory_core.get_recent_interactions(limit=3)
    print(f"Recent interactions: {recent.get('count')}")
    for interaction in recent.get('interactions', []):
        print(f"  - User: {interaction.get('user_prompt')[:50]}...")
        print(f"    Assistant: {interaction.get('assistant_response')[:50]}...")

    print("\n✓ Example completed successfully!")


if __name__ == "__main__":
    asyncio.run(main())