# MCP Memory Service - Troubleshooting Guide

## ✅ Fixed: Server Disconnection Issue

### Problem
"MCP memory: Server disconnected" error in Claude Desktop

### Solution Applied
1. **Created virtual environment** with all dependencies
2. **Created launcher script** (`launch_server.sh`) that activates venv
3. **Updated Claude Desktop config** to use the launcher script

### Current Configuration

```json
{
  "mcpServers": {
    "memory": {
      "command": "/Users/masa/Projects/managed/mcp-memory/launch_server.sh",
      "env": {
        "TURSO_URL": "your-turso-url",
        "TURSO_AUTH_TOKEN": "your-token",
        "MCP_DEBUG": "1"  // Set to "1" for debug, "0" for normal
      }
    }
  }
}
```

## Quick Verification

Run this command to verify everything is working:
```bash
python3 /Users/masa/Projects/managed/mcp-memory/test_mcp_connection.py
```

Expected output:
- ✅ All tests passed!
- Server initialized: Memory Service
- Found 8 tools
- Statistics retrieved successfully

## Monitoring the Service

### Watch Live Logs
```bash
# Monitor MCP server logs
tail -f ~/Library/Logs/Claude/mcp-server-memory.log

# Check main Claude logs
tail -f ~/Library/Logs/Claude/main.log

# Watch both
tail -f ~/Library/Logs/Claude/*.log | grep -i memory
```

### Debug Mode
Currently **ENABLED** (MCP_DEBUG=1) to help diagnose issues.
- You'll see detailed JSON-RPC communication in logs
- To disable: Edit config and set `"MCP_DEBUG": "0"`

## Common Issues & Solutions

### 1. Server Still Disconnects

**Check Python Environment:**
```bash
# Verify venv exists and has packages
cd /Users/masa/Projects/managed/mcp-memory
source venv/bin/activate
pip list | grep libsql
```

**Reinstall if needed:**
```bash
cd /Users/masa/Projects/managed/mcp-memory
rm -rf venv
python3 -m venv venv
source venv/bin/activate
pip install libsql-experimental python-dotenv pydantic
```

### 2. Tools Not Appearing

**Requirements:**
1. Claude Desktop fully restarted (Cmd+Q, not just close window)
2. NEW conversation started (existing ones won't have tools)
3. Wait a few seconds for tools to load

**Verify tools are available:**
```bash
# Test tool listing
echo -e '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}\n{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}' | /Users/masa/Projects/managed/mcp-memory/launch_server.sh 2>/dev/null | tail -1 | jq '.result.tools[].name'
```

### 3. Database Connection Issues

**Test database connection:**
```bash
cd /Users/masa/Projects/managed/mcp-memory
source venv/bin/activate
python test_direct.py
```

**Check credentials:**
```bash
# Verify .env file
cat /Users/masa/Projects/managed/mcp-memory/.env | grep TURSO
```

### 4. Permission Denied Errors

**Fix permissions:**
```bash
chmod +x /Users/masa/Projects/managed/mcp-memory/launch_server.sh
chmod -R 755 /Users/masa/Projects/managed/mcp-memory/venv/bin/
```

## Manual Testing

### Test Server Directly
```bash
# Initialize test
echo '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}' | \
  /Users/masa/Projects/managed/mcp-memory/launch_server.sh

# Get statistics
echo -e '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}\n{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"get_statistics","arguments":{}}}' | \
  /Users/masa/Projects/managed/mcp-memory/launch_server.sh
```

## File Locations

- **Config**: `~/Library/Application Support/Claude/claude_desktop_config.json`
- **Logs**: `~/Library/Logs/Claude/mcp-server-memory.log`
- **Service**: `/Users/masa/Projects/managed/mcp-memory/`
- **Launcher**: `/Users/masa/Projects/managed/mcp-memory/launch_server.sh`
- **Venv**: `/Users/masa/Projects/managed/mcp-memory/venv/`

## Reset Everything

If all else fails, complete reset:
```bash
# 1. Stop Claude Desktop
osascript -e 'quit app "Claude"'

# 2. Clear logs
rm ~/Library/Logs/Claude/mcp-server-memory.log

# 3. Rebuild environment
cd /Users/masa/Projects/managed/mcp-memory
rm -rf venv
python3 -m venv venv
source venv/bin/activate
pip install libsql-experimental python-dotenv pydantic

# 4. Test
python3 test_mcp_connection.py

# 5. Restart Claude Desktop
open -a "Claude"
```

## Success Indicators

When working correctly, you should see:
1. No "Server disconnected" errors
2. Tools available in new conversations
3. In logs: "Server started and connected successfully"
4. Tool responses returning data

## Current Status

✅ **FIXED**: Server connection is stable using venv launcher
📊 **Database**: Connected to Turso with 256 entities, 12+ memories
🔧 **Debug Mode**: Enabled for troubleshooting
🚀 **Ready**: Service configured and tested successfully