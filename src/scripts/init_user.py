#!/usr/bin/env python3
"""
Initialize default user for MCP Memory Service
Creates the default user bob@matsuoka.com if not exists
"""

import asyncio
import os
import sys
from pathlib import Path
from dotenv import load_dotenv

# Add parent directories to path for module imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from src.core.multi_tenant_memory_core import MultiTenantMemoryCore

# Load environment variables
load_dotenv()


async def initialize_default_user():
    """Initialize the default user bob@matsuoka.com"""

    # Get database credentials
    database_url = os.getenv('TURSO_URL')
    auth_token = os.getenv('TURSO_AUTH_TOKEN')

    if not database_url or not auth_token:
        print("Error: TURSO_URL and TURSO_AUTH_TOKEN environment variables are required")
        print("Please set them in your .env file or environment")
        return False

    print("Connecting to database...")

    # Initialize memory core
    memory_core = MultiTenantMemoryCore(database_url, auth_token)

    try:
        # Initialize database tables
        print("Initializing database tables...")
        success = await memory_core.initialize_database()
        if not success:
            print("Error: Failed to initialize database")
            return False

        # Create or get default user
        print("\nChecking for default user bob@matsuoka.com...")
        user_info = await memory_core.get_or_create_user_by_email(
            "bob@matsuoka.com",
            "Bob Matsuoka"
        )

        if user_info:
            print("\n" + "="*60)
            print("USER INITIALIZATION SUCCESSFUL")
            print("="*60)
            print(f"User Email: {user_info['email']}")
            print(f"User Name: {user_info.get('name', 'N/A')}")
            print(f"User ID: {user_info['id']}")

            # Only show API key if it was just created (contains 'api_key' field)
            if 'api_key' in user_info:
                print(f"\nNEW API KEY (save this, it won't be shown again):")
                print(f"  {user_info['api_key']}")
                print("\nAdd this to your .env file:")
                print(f"  MCP_USER_API_KEY={user_info['api_key']}")
            else:
                print("\nUser already exists (API key not shown for security)")

            print("="*60)

            # Add some initial memories for testing
            print("\nAdding initial test memories...")

            # Create privileged entity for Bob
            entity_id = await memory_core.create_entity(
                user_info['id'],
                {
                    "name": "Bob Matsuoka",
                    "entity_type": "person",
                    "person_type": "me",
                    "first_name": "Bob",
                    "last_name": "Matsuoka",
                    "description": "The primary user of this EVA instance",
                    "notes": "Privileged user with full access",
                    "tags": '["owner", "admin", "privileged"]'
                }
            )

            if entity_id:
                print(f"Created privileged entity (ID: {entity_id})")

                # Add some initial memories
                memories = [
                    {
                        "entity_id": entity_id,
                        "memory_type": "SYSTEM",
                        "description": "Bob Matsuoka is the primary user",
                        "details": "This is the privileged account with full system access",
                        "importance": 1.0
                    },
                    {
                        "entity_id": entity_id,
                        "memory_type": "LEARNED",
                        "description": "User preferences initialized",
                        "details": "Default preferences set for bob@matsuoka.com",
                        "importance": 0.8
                    },
                    {
                        "entity_id": entity_id,
                        "memory_type": "MEMORY",
                        "description": "System initialized",
                        "details": f"EVA Memory Service initialized for {user_info['email']}",
                        "importance": 0.5
                    }
                ]

                for memory in memories:
                    memory_id = await memory_core.create_memory(user_info['id'], memory)
                    if memory_id:
                        print(f"  Added {memory['memory_type']} memory (ID: {memory_id})")

            print("\n✅ Initialization complete!")
            return True

        else:
            print("Error: Failed to create or retrieve user")
            return False

    except Exception as e:
        print(f"Error during initialization: {e}")
        import traceback
        traceback.print_exc()
        return False

    finally:
        # Close database connection
        await memory_core.close()


def main():
    """Main entry point"""
    print("MCP Memory Service - User Initialization")
    print("-" * 40)

    # Run async initialization
    success = asyncio.run(initialize_default_user())

    if success:
        print("\nYou can now use the MCP Memory Service with bob@matsuoka.com")
        print("Start the server with: python -m src.mcp.server")
    else:
        print("\n❌ Initialization failed. Please check the errors above.")
        sys.exit(1)


if __name__ == "__main__":
    main()