#!/usr/bin/env python3
"""
Test Multi-Tenant Isolation
Verifies that user data is properly isolated and bob@matsuoka.com is the default
"""

import asyncio
import os
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent))

from src.core.multi_tenant_memory_core import MultiTenantMemoryCore
from src.core.memory_core import MemoryCore
from src.models.models import Memory, Entity
from dotenv import load_dotenv

# Load environment
load_dotenv()


async def test_multi_tenant_isolation():
    """Test multi-tenant isolation with multiple users"""

    print("=" * 60)
    print("MULTI-TENANT ISOLATION TEST")
    print("=" * 60)

    # Get database credentials
    database_url = os.getenv('TURSO_URL')
    auth_token = os.getenv('TURSO_AUTH_TOKEN')

    if not database_url or not auth_token:
        print("Error: TURSO_URL and TURSO_AUTH_TOKEN required")
        return False

    # Initialize multi-tenant core directly
    mt_core = MultiTenantMemoryCore(database_url, auth_token)

    try:
        # Initialize database
        print("\n1. Initializing database...")
        await mt_core.initialize_database()
        print("   ✅ Database initialized")

        # Create or get bob@matsuoka.com
        print("\n2. Creating/retrieving bob@matsuoka.com...")
        bob_user = await mt_core.get_or_create_user_by_email("bob@matsuoka.com", "Bob Matsuoka")
        bob_id = bob_user["id"]
        print(f"   ✅ Bob's user ID: {bob_id}")

        # Create or get alice@test.com
        print("\n3. Creating/retrieving alice@test.com...")
        alice_user = await mt_core.get_or_create_user_by_email("alice@test.com", "Alice Test")
        alice_id = alice_user["id"]
        print(f"   ✅ Alice's user ID: {alice_id}")

        # Add entity for Bob
        print("\n4. Adding entity for Bob...")
        bob_entity_id = await mt_core.create_entity(bob_id, {
            "name": "Bob's Project",
            "entity_type": "project",
            "description": "Bob's personal project"
        })
        print(f"   ✅ Created entity ID {bob_entity_id} for Bob")

        # Add entity for Alice
        print("\n5. Adding entity for Alice...")
        alice_entity_id = await mt_core.create_entity(alice_id, {
            "name": "Alice's Project",
            "entity_type": "project",
            "description": "Alice's personal project"
        })
        print(f"   ✅ Created entity ID {alice_entity_id} for Alice")

        # Add memory for Bob
        print("\n6. Adding memory for Bob...")
        bob_memory_id = await mt_core.create_memory(bob_id, {
            "entity_id": bob_entity_id,
            "memory_type": "MEMORY",
            "description": "Bob's important note",
            "details": "This is Bob's private information",
            "importance": 0.9
        })
        print(f"   ✅ Created memory ID {bob_memory_id} for Bob")

        # Add memory for Alice
        print("\n7. Adding memory for Alice...")
        alice_memory_id = await mt_core.create_memory(alice_id, {
            "entity_id": alice_entity_id,
            "memory_type": "MEMORY",
            "description": "Alice's important note",
            "details": "This is Alice's private information",
            "importance": 0.9
        })
        print(f"   ✅ Created memory ID {alice_memory_id} for Alice")

        # Test isolation: Bob searches for his data
        print("\n8. Testing isolation - Bob searches for 'project'...")
        bob_results = await mt_core.search(bob_id, "project", limit=10)
        bob_entities = bob_results.get("entities", [])
        bob_memories = bob_results.get("memories", [])

        print(f"   Found {len(bob_entities)} entities for Bob:")
        for entity in bob_entities:
            print(f"     - {entity.get('name')}: {entity.get('description')}")

        print(f"   Found {len(bob_memories)} memories for Bob:")
        for memory in bob_memories:
            print(f"     - {memory.get('description')}: {memory.get('details')}")

        # Verify Bob only sees his own data
        bob_has_only_own_data = all(
            "Bob" in str(e.get("name", "")) or "Bob" in str(e.get("description", ""))
            for e in bob_entities
        )

        # Test isolation: Alice searches for her data
        print("\n9. Testing isolation - Alice searches for 'project'...")
        alice_results = await mt_core.search(alice_id, "project", limit=10)
        alice_entities = alice_results.get("entities", [])
        alice_memories = alice_results.get("memories", [])

        print(f"   Found {len(alice_entities)} entities for Alice:")
        for entity in alice_entities:
            print(f"     - {entity.get('name')}: {entity.get('description')}")

        print(f"   Found {len(alice_memories)} memories for Alice:")
        for memory in alice_memories:
            print(f"     - {memory.get('description')}: {memory.get('details')}")

        # Verify Alice only sees her own data
        alice_has_only_own_data = all(
            "Alice" in str(e.get("name", "")) or "Alice" in str(e.get("description", ""))
            for e in alice_entities
        )

        # Test wrapper with default user
        print("\n10. Testing MemoryCore wrapper (should use bob@matsuoka.com)...")
        wrapper = MemoryCore(database_url, auth_token)
        await wrapper.initialize_database()

        # Search using wrapper (should get Bob's data)
        wrapper_result = await wrapper.search_entities("project")
        wrapper_entities = wrapper_result.data if wrapper_result.success else []

        print(f"   Wrapper found {len(wrapper_entities)} entities")
        for entity in wrapper_entities:
            print(f"     - {entity.get('name')}: {entity.get('description')}")

        # Verify wrapper uses Bob's context
        wrapper_uses_bob = any(
            "Bob" in str(e.get("name", "")) or "Bob" in str(e.get("description", ""))
            for e in wrapper_entities
        )

        # Results
        print("\n" + "=" * 60)
        print("TEST RESULTS")
        print("=" * 60)

        if bob_has_only_own_data:
            print("✅ Bob sees only his own data")
        else:
            print("❌ Bob sees other users' data (isolation failure)")

        if alice_has_only_own_data:
            print("✅ Alice sees only her own data")
        else:
            print("❌ Alice sees other users' data (isolation failure)")

        if wrapper_uses_bob:
            print("✅ MemoryCore wrapper defaults to bob@matsuoka.com")
        else:
            print("❌ MemoryCore wrapper not using correct default user")

        # Overall result
        all_tests_pass = bob_has_only_own_data and alice_has_only_own_data and wrapper_uses_bob

        print("\n" + "=" * 60)
        if all_tests_pass:
            print("🎉 ALL TESTS PASSED - Multi-tenant isolation working!")
        else:
            print("⚠️  SOME TESTS FAILED - Check isolation implementation")
        print("=" * 60)

        return all_tests_pass

    except Exception as e:
        print(f"\n❌ Test failed with error: {e}")
        import traceback
        traceback.print_exc()
        return False

    finally:
        # Clean up
        await mt_core.close()
        if 'wrapper' in locals():
            await wrapper.close()


def main():
    """Main entry point"""
    success = asyncio.run(test_multi_tenant_isolation())
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()