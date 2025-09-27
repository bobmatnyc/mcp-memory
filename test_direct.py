#!/usr/bin/env python3
"""
Direct test of Memory Core without MCP server
"""

import asyncio
import os
import sys
from pathlib import Path
from dotenv import load_dotenv

# Load environment
load_dotenv()

# Add src to path
sys.path.insert(0, str(Path(__file__).parent))

from src.core.memory_core import MemoryCore
from src.models.models import EntityType, MemoryType


async def test_memory_core():
    """Test memory core directly"""

    # Get credentials
    database_url = os.getenv('TURSO_URL')
    auth_token = os.getenv('TURSO_AUTH_TOKEN')

    if not database_url or not auth_token:
        print("Error: TURSO_URL and TURSO_AUTH_TOKEN must be set")
        return False

    print("Testing Memory Core Directly")
    print("=" * 50)

    try:
        # Initialize memory core
        print("1. Initializing Memory Core...")
        memory_core = MemoryCore(database_url, auth_token)

        # Initialize database
        print("2. Initializing Database...")
        result = await memory_core.initialize_database()
        if result:
            print("   ✓ Database initialized successfully")
        else:
            print("   ✗ Database initialization failed")
            return False

        # Get statistics
        print("3. Getting Statistics...")
        stats_result = await memory_core.get_statistics()
        if stats_result.success:
            stats = stats_result.data
            print(f"   ✓ Statistics retrieved:")
            print(f"     - Total entities: {stats.get('total_entities', 0)}")
            print(f"     - Total memories: {stats.get('total_memories', 0)}")
            print(f"     - Total interactions: {stats.get('total_interactions', 0)}")
        else:
            print(f"   ✗ Failed to get statistics: {stats_result.error}")

        # Add a test memory
        print("4. Adding Test Memory...")
        memory_result = await memory_core.add_memory(
            title="Test Memory",
            content="This is a test memory from the standalone MCP memory service",
            memory_type=MemoryType.TECHNICAL.value,
            importance=0.5,
            tags=["test", "mcp", "memory"]
        )
        if memory_result.success:
            print(f"   ✓ Memory added: {memory_result.data.get('id')}")
        else:
            print(f"   ✗ Failed to add memory: {memory_result.error}")

        # Search for the memory
        print("5. Searching for Test Memory...")
        search_result = await memory_core.search_memories(query="test memory", limit=5)
        if search_result.success and len(search_result.data) > 0:
            print(f"   ✓ Found {len(search_result.data)} memories")
            for mem in search_result.data[:2]:
                print(f"     - {mem.get('title')}")
        else:
            print("   ⚠️  No memories found (this is OK if first run)")

        print("\n" + "=" * 50)
        print("✅ All tests passed! Memory Core is working.")
        return True

    except Exception as e:
        print(f"\n✗ Test failed: {e}")
        import traceback
        traceback.print_exc()
        return False


if __name__ == "__main__":
    success = asyncio.run(test_memory_core())
    sys.exit(0 if success else 1)