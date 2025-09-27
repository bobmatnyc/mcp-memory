#!/usr/bin/env python3
"""Basic test for server with buffer"""

import asyncio
import sys
from pathlib import Path
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).parent))

# Load environment variables
load_dotenv()

async def test():
    print("Starting test...")

    try:
        from src.mcp.server import MCPServer
        print("Imported MCPServer")

        server = MCPServer(enable_buffer=True)
        print("Created server instance")

        success = await server.initialize_server()
        print(f"Server initialization: {success}")

        if success:
            # Test memory add
            result = await server.handle_memory_add(
                title="Test Memory",
                content="Test Content"
            )
            print(f"Memory add result: {result}")

            # Shutdown
            await server.shutdown()
            print("Server shutdown complete")

        return success

    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
        return False

if __name__ == "__main__":
    result = asyncio.run(test())
    print(f"Test {'PASSED' if result else 'FAILED'}")