# MCP Memory Service - Setup Guide

## Quick Start

1. **Install dependencies**:
```bash
cd /Users/masa/Projects/managed/mcp-memory
pip install -r requirements.txt
```

2. **Configure Turso database**:
```bash
# Copy .env.example to .env
cp .env.example .env

# Edit .env with your Turso credentials:
# TURSO_URL=libsql://your-database.turso.io
# TURSO_AUTH_TOKEN=your-auth-token
```

3. **Test the installation**:
```bash
# Test memory core directly
python test_direct.py

# Test MCP server
python test_basic_functionality.py
```

## Claude Desktop Integration

Add to your Claude Desktop config file:
`~/Library/Application Support/Claude/claude_desktop_config.json`

```json
{
  "mcpServers": {
    "memory": {
      "command": "python",
      "args": ["/Users/masa/Projects/managed/mcp-memory/src/mcp/server.py"],
      "env": {
        "TURSO_URL": "libsql://your-database.turso.io",
        "TURSO_AUTH_TOKEN": "your-auth-token"
      }
    }
  }
}
```

## Usage Examples

### As Python Library

```python
from src.core.memory_core import MemoryCore

# Initialize with Turso credentials
memory_core = MemoryCore(database_url, auth_token)

# Initialize database
await memory_core.initialize_database()

# Add memory
result = await memory_core.add_memory(
    title="Important Note",
    content="Remember this for later",
    memory_type="MEMORY"
)

# Search memories
results = await memory_core.search_memories("important")
```

### As MCP Server

Start the server:
```bash
python src/mcp/server.py
```

Or use the CLI wrapper:
```bash
python src/cli.py
```

## Available MCP Tools

- `memory_add` - Add new memory to database
- `memory_search` - Search memories by query
- `memory_delete` - Delete memory by ID (soft delete)
- `entity_create` - Create new entity (person, org, project)
- `entity_search` - Search entities
- `entity_update` - Update entity fields
- `unified_search` - Search across all data types
- `get_statistics` - Get database statistics
- `get_recent_interactions` - Get recent interactions
- `get_tiered_memories` - Get memories by tier (SYSTEM, LEARNED, MEMORY)

## Architecture

The service implements EVA's 3-tier memory system:
- **SYSTEM** - Immutable core principles
- **LEARNED** - Patterns learned from interactions
- **MEMORY** - General interaction memories

All data is stored in Turso (cloud SQLite) with no local fallback.

## Testing

Run the test suite:
```bash
# Basic functionality test
python test_basic_functionality.py

# Direct memory core test
python test_direct.py

# Client examples
python examples/client_example.py
python examples/mcp_client_example.py
```

## Troubleshooting

If you encounter issues:

1. Check environment variables are set correctly
2. Verify Turso database is accessible
3. Enable debug mode: `MCP_DEBUG=1 python src/mcp/server.py`
4. Check logs in stderr output

## Development

The project structure:
```
mcp-memory/
├── src/
│   ├── core/          # Memory core implementation
│   ├── models/        # Data models
│   ├── mcp/          # MCP server
│   └── cli.py        # CLI entry point
├── examples/         # Usage examples
└── tests/           # Test files
```

To contribute:
1. Follow existing code patterns
2. Add tests for new features
3. Update documentation
4. Use type hints throughout