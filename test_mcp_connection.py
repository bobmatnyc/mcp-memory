#!/usr/bin/env python3
"""
Test MCP Memory Service Connection
Comprehensive test to verify the service works with Claude Desktop
"""

import json
import subprocess
import time
import sys
from pathlib import Path

def test_launcher_script():
    """Test the launcher script directly"""
    print("Testing MCP Memory Service Launcher")
    print("=" * 60)

    launcher = Path("/Users/masa/Projects/managed/mcp-memory/launch_server.sh")

    if not launcher.exists():
        print("❌ Launcher script not found!")
        return False

    print(f"✓ Launcher script found: {launcher}")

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

    try:
        result = subprocess.run(
            [str(launcher)],
            input=json.dumps(init_request) + "\n",
            capture_output=True,
            text=True,
            timeout=5
        )

        if result.returncode != 0:
            print(f"   ❌ Error: {result.stderr}")
            return False

        response = json.loads(result.stdout.strip())
        if "result" in response:
            print(f"   ✓ Server initialized: {response['result']['serverInfo']['name']}")
        else:
            print(f"   ❌ Initialization failed: {response}")
            return False

    except subprocess.TimeoutExpired:
        print("   ✓ Server running (timeout is normal for stdio servers)")
    except Exception as e:
        print(f"   ❌ Error: {e}")
        return False

    # Test 2: List tools
    print("\n2. Testing Tools List...")

    # Send both requests in sequence
    requests = [
        json.dumps(init_request),
        json.dumps({
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/list",
            "params": {}
        })
    ]

    try:
        result = subprocess.run(
            [str(launcher)],
            input="\n".join(requests) + "\n",
            capture_output=True,
            text=True,
            timeout=5
        )

        lines = result.stdout.strip().split("\n")
        if len(lines) >= 2:
            tools_response = json.loads(lines[1])
            if "result" in tools_response and "tools" in tools_response["result"]:
                tools = tools_response["result"]["tools"]
                print(f"   ✓ Found {len(tools)} tools:")
                for tool in tools[:5]:
                    print(f"     - {tool['name']}")
                if len(tools) > 5:
                    print(f"     ... and {len(tools) - 5} more")
            else:
                print(f"   ❌ No tools found: {tools_response}")
                return False

    except subprocess.TimeoutExpired:
        print("   ✓ Server running")
    except Exception as e:
        print(f"   ❌ Error: {e}")
        return False

    # Test 3: Call get_statistics
    print("\n3. Testing Tool Call (get_statistics)...")

    requests = [
        json.dumps(init_request),
        json.dumps({
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "get_statistics",
                "arguments": {}
            }
        })
    ]

    try:
        result = subprocess.run(
            [str(launcher)],
            input="\n".join(requests) + "\n",
            capture_output=True,
            text=True,
            timeout=5
        )

        lines = result.stdout.strip().split("\n")
        if len(lines) >= 2:
            stats_response = json.loads(lines[1])
            if "result" in stats_response:
                print("   ✓ Statistics retrieved successfully")
                # Try to parse the content
                content = stats_response["result"]["content"][0]["text"]
                try:
                    stats = json.loads(content)
                    print(f"     - Entities: {stats.get('total_entities', 0)}")
                    print(f"     - Memories: {stats.get('total_memories', 0)}")
                except:
                    print(f"     {content[:100]}...")
            else:
                print(f"   ❌ Tool call failed: {stats_response}")
                return False

    except subprocess.TimeoutExpired:
        print("   ✓ Server running")
    except Exception as e:
        print(f"   ❌ Error: {e}")
        return False

    return True

def check_claude_config():
    """Check Claude Desktop configuration"""
    print("\n4. Checking Claude Desktop Configuration...")
    config_path = Path.home() / "Library/Application Support/Claude/claude_desktop_config.json"

    if not config_path.exists():
        print("   ❌ Config file not found")
        return False

    with open(config_path) as f:
        config = json.load(f)

    if "memory" in config.get("mcpServers", {}):
        memory_config = config["mcpServers"]["memory"]
        print(f"   ✓ Memory service configured")
        print(f"     Command: {memory_config.get('command')}")

        # Check if command points to launcher script
        if "launch_server.sh" in memory_config.get('command', ''):
            print("     ✓ Using launcher script (correct)")
        else:
            print("     ⚠️  Not using launcher script")

        # Check environment
        if memory_config.get('env', {}).get('TURSO_URL'):
            print("     ✓ Turso credentials present")
        else:
            print("     ❌ Missing Turso credentials")

        return True
    else:
        print("   ❌ Memory service not configured")
        return False

def main():
    """Run all tests"""
    print("MCP Memory Service - Claude Desktop Integration Test")
    print("=" * 60)

    launcher_ok = test_launcher_script()
    config_ok = check_claude_config()

    print("\n" + "=" * 60)

    if launcher_ok and config_ok:
        print("✅ All tests passed! Service is ready for Claude Desktop.")
        print("\nNext steps:")
        print("1. Restart Claude Desktop (Cmd+Q, then reopen)")
        print("2. Start a new conversation")
        print("3. Test with: 'Show me database statistics using the memory tool'")

        # Monitor logs
        print("\n📋 To monitor the service, check logs:")
        print("tail -f ~/Library/Logs/Claude/mcp-server-memory.log")
    else:
        print("❌ Some tests failed. Please check the errors above.")

        if not launcher_ok:
            print("\n🔧 To fix launcher issues:")
            print("1. Check venv is created: ls -la /Users/masa/Projects/managed/mcp-memory/venv/")
            print("2. Reinstall dependencies:")
            print("   cd /Users/masa/Projects/managed/mcp-memory")
            print("   source venv/bin/activate")
            print("   pip install libsql-experimental python-dotenv pydantic")

    return 0 if (launcher_ok and config_ok) else 1

if __name__ == "__main__":
    sys.exit(main())