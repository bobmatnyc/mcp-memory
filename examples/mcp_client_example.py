#!/usr/bin/env python3
"""
Example MCP client for Memory Service
Demonstrates how to interact with the MCP server via JSON-RPC
"""

import asyncio
import json
import subprocess
import os
from typing import Any, Dict, Optional
from dotenv import load_dotenv

# Load environment variables
load_dotenv()


class MCPClient:
    """Simple MCP client for testing the memory service"""

    def __init__(self, command: str, env: Optional[Dict[str, str]] = None):
        """Initialize MCP client with server command"""
        self.command = command
        self.env = env or os.environ.copy()
        self.process = None
        self.request_id = 0

    async def start(self):
        """Start the MCP server process"""
        self.process = await asyncio.create_subprocess_exec(
            *self.command.split(),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=self.env
        )

        # Initialize the server
        response = await self.request("initialize", {
            "protocolVersion": "2024-11-05",
            "clientInfo": {
                "name": "test-client",
                "version": "1.0.0"
            }
        })

        return response

    async def request(self, method: str, params: Optional[Dict[str, Any]] = None) -> Dict:
        """Send a request to the MCP server"""
        if not self.process:
            raise RuntimeError("Server not started")

        self.request_id += 1
        request = {
            "jsonrpc": "2.0",
            "id": self.request_id,
            "method": method,
            "params": params or {}
        }

        # Send request
        request_json = json.dumps(request) + "\n"
        self.process.stdin.write(request_json.encode())
        await self.process.stdin.drain()

        # Read response
        response_line = await self.process.stdout.readline()
        response = json.loads(response_line.decode())

        if "error" in response:
            raise Exception(f"MCP Error: {response['error']}")

        return response.get("result", {})

    async def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Any:
        """Call a tool on the MCP server"""
        return await self.request("tools/call", {
            "name": tool_name,
            "arguments": arguments
        })

    async def list_tools(self) -> list:
        """List available tools"""
        result = await self.request("tools/list")
        return result.get("tools", [])

    async def stop(self):
        """Stop the MCP server"""
        if self.process:
            self.process.terminate()
            await self.process.wait()


async def main():
    """Example usage of the MCP Memory Service"""

    # Get credentials from environment
    database_url = os.getenv('TURSO_URL')
    auth_token = os.getenv('TURSO_AUTH_TOKEN')

    if not database_url or not auth_token:
        print("Error: Please set TURSO_URL and TURSO_AUTH_TOKEN environment variables")
        return

    print("Starting MCP Memory Service...")

    # Create MCP client
    client = MCPClient(
        command="python src/mcp/server.py",
        env={
            **os.environ,
            "TURSO_URL": database_url,
            "TURSO_AUTH_TOKEN": auth_token,
            "MCP_DEBUG": "0"  # Set to "1" for debug output
        }
    )

    try:
        # Start the server
        init_result = await client.start()
        print(f"✓ Server initialized: {init_result['serverInfo']['name']} v{init_result['serverInfo']['version']}")

        # List available tools
        print("\n1. Available Tools")
        print("-" * 40)
        tools = await client.list_tools()
        for tool in tools:
            print(f"  - {tool['name']}: {tool['description']}")

        # Create an entity
        print("\n2. Creating Entity")
        print("-" * 40)
        entity_result = await client.call_tool("entity_create", {
            "name": "Alice Smith",
            "entity_type": "person",
            "person_type": "colleague",
            "company": "TechCorp",
            "title": "Product Manager",
            "tags": ["product", "management", "ai"]
        })
        print(f"Created entity: {entity_result['content'][0]['text']}")

        # Add a memory
        print("\n3. Adding Memory")
        print("-" * 40)
        memory_result = await client.call_tool("memory_add", {
            "title": "Product Review Meeting",
            "content": "Alice presented the Q4 roadmap focusing on AI integration features",
            "memory_type": "professional",
            "importance": 0.7,
            "tags": ["meeting", "product", "roadmap"]
        })
        print(f"Added memory: {memory_result['content'][0]['text']}")

        # Search memories
        print("\n4. Searching Memories")
        print("-" * 40)
        search_result = await client.call_tool("memory_search", {
            "query": "roadmap",
            "limit": 5
        })
        print(f"Search results: {search_result['content'][0]['text']}")

        # Get statistics
        print("\n5. Database Statistics")
        print("-" * 40)
        stats_result = await client.call_tool("get_statistics", {})
        print(f"Statistics: {stats_result['content'][0]['text']}")

        # Unified search
        print("\n6. Unified Search")
        print("-" * 40)
        unified_result = await client.call_tool("unified_search", {
            "query": "alice",
            "limit": 10
        })
        print(f"Unified search: {unified_result['content'][0]['text']}")

        print("\n✓ MCP client example completed successfully!")

    except Exception as e:
        print(f"Error: {e}")
    finally:
        # Stop the server
        await client.stop()
        print("\nServer stopped")


if __name__ == "__main__":
    asyncio.run(main())