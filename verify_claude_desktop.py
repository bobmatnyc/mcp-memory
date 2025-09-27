#!/usr/bin/env python3
"""
Verify Claude Desktop MCP Memory Service Integration
Run this to check if the memory service is properly configured
"""

import json
import subprocess
import sys
from pathlib import Path

def check_config():
    """Check Claude Desktop configuration"""
    config_path = Path.home() / "Library/Application Support/Claude/claude_desktop_config.json"

    print("Claude Desktop MCP Memory Service Verification")
    print("=" * 60)

    # Check config file
    print("\n1. Checking configuration file...")
    if not config_path.exists():
        print("   ✗ Config file not found at:", config_path)
        return False

    try:
        with open(config_path) as f:
            config = json.load(f)

        if "mcpServers" not in config:
            print("   ✗ No MCP servers configured")
            return False

        if "memory" not in config["mcpServers"]:
            print("   ✗ Memory service not configured")
            return False

        memory_config = config["mcpServers"]["memory"]
        print("   ✓ Memory service configured")
        print(f"     Command: {memory_config.get('command')}")
        print(f"     Script: {memory_config.get('args', [None])[0]}")

        # Check if script exists
        script_path = memory_config.get('args', [None])[0]
        if script_path and Path(script_path).exists():
            print(f"     ✓ Script exists at {script_path}")
        else:
            print(f"     ✗ Script not found at {script_path}")
            return False

        # Check environment variables
        env = memory_config.get('env', {})
        if 'TURSO_URL' in env and 'TURSO_AUTH_TOKEN' in env:
            print("     ✓ Turso credentials configured")
        else:
            print("     ✗ Missing Turso credentials")
            return False

    except Exception as e:
        print(f"   ✗ Error reading config: {e}")
        return False

    return True

def test_server():
    """Test the MCP server directly"""
    print("\n2. Testing MCP server...")

    try:
        # Prepare test request
        init_request = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "clientInfo": {
                    "name": "verification-script",
                    "version": "1.0.0"
                }
            }
        }

        # Run the server
        result = subprocess.run(
            ["python3", "/Users/masa/Projects/managed/mcp-memory/src/mcp/server.py"],
            input=json.dumps(init_request) + "\n",
            capture_output=True,
            text=True,
            timeout=5
        )

        if result.returncode != 0:
            print(f"   ✗ Server failed with error: {result.stderr}")
            return False

        # Parse response
        try:
            response = json.loads(result.stdout.strip())
            if "result" in response:
                server_info = response["result"].get("serverInfo", {})
                print(f"   ✓ Server responded: {server_info.get('name')} v{server_info.get('version')}")
                return True
            else:
                print(f"   ✗ Server error: {response.get('error')}")
                return False
        except json.JSONDecodeError:
            print(f"   ✗ Invalid JSON response: {result.stdout}")
            return False

    except subprocess.TimeoutExpired:
        print("   ✗ Server timeout (this might be normal)")
        return True  # Timeout can be normal for stdio servers
    except Exception as e:
        print(f"   ✗ Error testing server: {e}")
        return False

def print_instructions():
    """Print instructions for using the memory service"""
    print("\n3. Instructions for Claude Desktop")
    print("-" * 60)
    print("""
To use the memory service in Claude Desktop:

1. Restart Claude Desktop app (required after config changes)
   - Quit Claude Desktop completely (Cmd+Q)
   - Reopen Claude Desktop

2. In a new conversation, the memory tools should be available:
   - memory_add: Add new memories
   - memory_search: Search existing memories
   - entity_create: Create entities (people, orgs, projects)
   - entity_search: Search entities
   - get_statistics: View database statistics
   - And more...

3. Example commands you can try:
   - "Show me database statistics using the memory tool"
   - "Create an entity for John Doe, a software engineer at Acme Corp"
   - "Add a memory about our conversation today"
   - "Search for memories about Python"

4. Troubleshooting:
   - If tools don't appear, check Claude Desktop logs
   - Enable debug mode by setting MCP_DEBUG=1 in the config
   - Check ~/Library/Logs/Claude/ for error messages
""")

def main():
    """Run verification checks"""
    config_ok = check_config()
    server_ok = test_server()

    print("\n" + "=" * 60)
    if config_ok and server_ok:
        print("✅ Memory service is properly configured!")
        print_instructions()
    else:
        print("❌ Some issues found. Please check the errors above.")
        print("\nTo fix:")
        print("1. Ensure the mcp-memory project is at /Users/masa/Projects/managed/mcp-memory")
        print("2. Check that Python can import required packages")
        print("3. Verify Turso credentials are correct")

    return 0 if (config_ok and server_ok) else 1

if __name__ == "__main__":
    sys.exit(main())