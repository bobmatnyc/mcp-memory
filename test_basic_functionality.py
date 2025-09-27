#!/usr/bin/env python3
"""
Basic functionality test for MCP Memory Service
Tests that the service can start and respond to basic requests
"""

import json
import os
import sys
import subprocess
import time
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent))


def test_mcp_server():
    """Test basic MCP server functionality"""

    # Check for required environment variables
    if not os.getenv('TURSO_URL') or not os.getenv('TURSO_AUTH_TOKEN'):
        print("⚠️  TURSO_URL and TURSO_AUTH_TOKEN must be set")
        print("   Please copy .env.example to .env and add your credentials")
        return False

    print("Testing MCP Memory Service...")
    print("=" * 50)

    # Start the MCP server as a subprocess
    process = subprocess.Popen(
        [sys.executable, 'src/mcp/server.py'],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
        universal_newlines=True
    )

    try:
        # Test 1: Initialize
        print("\n1. Testing Initialize...")
        init_request = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "clientInfo": {
                    "name": "test-client",
                    "version": "1.0.0"
                }
            }
        }

        process.stdin.write(json.dumps(init_request) + "\n")
        process.stdin.flush()

        response = process.stdout.readline()
        init_response = json.loads(response)

        if "result" in init_response:
            print(f"   ✓ Server initialized: {init_response['result']['serverInfo']['name']}")
        else:
            print(f"   ✗ Initialize failed: {init_response.get('error')}")
            return False

        # Test 2: List tools
        print("\n2. Testing Tools List...")
        tools_request = {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/list",
            "params": {}
        }

        process.stdin.write(json.dumps(tools_request) + "\n")
        process.stdin.flush()

        response = process.stdout.readline()
        tools_response = json.loads(response)

        if "result" in tools_response:
            tools = tools_response['result']['tools']
            print(f"   ✓ Found {len(tools)} tools:")
            for tool in tools[:3]:  # Show first 3 tools
                print(f"     - {tool['name']}")
            if len(tools) > 3:
                print(f"     ... and {len(tools) - 3} more")
        else:
            print(f"   ✗ Tools list failed: {tools_response.get('error')}")
            return False

        # Test 3: Call a tool (get_statistics)
        print("\n3. Testing Tool Call (get_statistics)...")
        stats_request = {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "get_statistics",
                "arguments": {}
            }
        }

        process.stdin.write(json.dumps(stats_request) + "\n")
        process.stdin.flush()

        response = process.stdout.readline()
        stats_response = json.loads(response)

        if "result" in stats_response:
            content = stats_response['result']['content'][0]['text']
            print("   ✓ Statistics retrieved successfully")
            # Parse and show some stats
            try:
                stats_data = json.loads(content)
                print(f"     - Total entities: {stats_data.get('total_entities', 0)}")
                print(f"     - Total memories: {stats_data.get('total_memories', 0)}")
            except:
                print(f"     {content[:100]}...")
        else:
            print(f"   ✗ Tool call failed: {stats_response.get('error')}")
            return False

        print("\n" + "=" * 50)
        print("✓ All tests passed! MCP server is working correctly.")
        return True

    except Exception as e:
        print(f"\n✗ Test failed with error: {e}")
        return False
    finally:
        # Terminate the subprocess
        process.terminate()
        time.sleep(0.5)
        process.kill()


def test_memory_core():
    """Test that memory core can be imported and initialized"""
    print("\nTesting Memory Core Import...")
    print("=" * 50)

    try:
        from src.core.memory_core import MemoryCore
        from src.models.models import Entity, Memory, MemoryType

        print("✓ Successfully imported MemoryCore")
        print("✓ Successfully imported models")

        # Check for Turso credentials
        database_url = os.getenv('TURSO_URL')
        auth_token = os.getenv('TURSO_AUTH_TOKEN')

        if database_url and auth_token:
            print("✓ Turso credentials found in environment")
            print(f"  Database URL: {database_url[:30]}...")
        else:
            print("⚠️  Turso credentials not found")
            print("  Set TURSO_URL and TURSO_AUTH_TOKEN in .env file")

        return True
    except Exception as e:
        print(f"✗ Import failed: {e}")
        return False


def main():
    """Run all tests"""
    print("MCP Memory Service - Basic Functionality Test")
    print("=" * 50)

    # Check Python version
    print(f"Python version: {sys.version}")

    # Test imports
    if not test_memory_core():
        print("\n⚠️  Fix import issues before testing MCP server")
        sys.exit(1)

    # Test MCP server
    if test_mcp_server():
        print("\n✅ All tests completed successfully!")
        sys.exit(0)
    else:
        print("\n❌ Some tests failed")
        sys.exit(1)


if __name__ == "__main__":
    main()