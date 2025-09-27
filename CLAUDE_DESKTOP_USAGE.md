# Claude Desktop Memory Service - Usage Guide

## ✅ Configuration Complete!

Your Claude Desktop is now configured to use the MCP Memory Service with your Turso database.

## Quick Start

### 1. Restart Claude Desktop
**Important:** After configuration changes, you must:
- Completely quit Claude Desktop (Cmd+Q on Mac)
- Reopen Claude Desktop

### 2. Available Memory Tools

Once restarted, these tools will be available in any conversation:

| Tool | Description | Example Usage |
|------|-------------|---------------|
| `memory_add` | Add new memory | "Add a memory that I prefer Python over Java" |
| `memory_search` | Search memories | "Search my memories for project ideas" |
| `memory_delete` | Delete memory | "Delete memory with ID abc123" |
| `entity_create` | Create entity | "Create an entity for John Doe at Acme Corp" |
| `entity_search` | Search entities | "Find all entities from Acme Corp" |
| `entity_update` | Update entity | "Update John's title to Senior Engineer" |
| `get_statistics` | Database stats | "Show me my memory database statistics" |
| `get_recent_interactions` | Recent activity | "Show my recent interactions" |

### 3. Example Conversations

#### Creating Memories
```
You: "Remember that I'm working on a machine learning project using PyTorch"
Claude: [Uses memory_add tool to store this information]
```

#### Searching Memories
```
You: "What do you remember about my projects?"
Claude: [Uses memory_search tool to find relevant memories]
```

#### Managing Entities
```
You: "Create an entity for my colleague Sarah Chen, she's a data scientist at TechCorp"
Claude: [Uses entity_create tool to add Sarah to your database]
```

#### Viewing Statistics
```
You: "How many memories and entities do I have stored?"
Claude: [Uses get_statistics tool to show database summary]
```

## 3-Tier Memory System

The service implements EVA's hierarchical memory system:

- **SYSTEM** - Immutable core principles and rules
- **LEARNED** - Patterns learned from your interactions
- **MEMORY** - General conversation memories and facts

## Current Database Status

Based on the latest check:
- **256** entities stored
- **12+** memories recorded
- Connected to: `ai-memory-bobmatnyc.aws-us-east-1.turso.io`

## Troubleshooting

### Tools Not Appearing?

1. **Check Claude Desktop was restarted** - Config changes require a full restart
2. **Verify in a NEW conversation** - Existing conversations won't have the tools
3. **Check logs** if issues persist:
   ```bash
   # View Claude Desktop logs
   tail -f ~/Library/Logs/Claude/*.log
   ```

### Enable Debug Mode

To see detailed MCP communication:

1. Edit the config to set `MCP_DEBUG` to "1":
   ```json
   "env": {
     "MCP_DEBUG": "1"
   }
   ```
2. Restart Claude Desktop
3. Check logs for detailed output

### Manual Verification

Run the verification script:
```bash
python3 /Users/masa/Projects/managed/mcp-memory/verify_claude_desktop.py
```

## Privacy & Data

- All memories are stored in your personal Turso database
- Data never leaves your control
- You can delete any memory at any time
- The service only responds to your requests

## Advanced Usage

### Tiered Memory Queries
You can specifically query different memory tiers:
- "Show me my SYSTEM memories" - Core principles
- "What patterns have you LEARNED about me?" - Learned behaviors
- "List my recent MEMORY entries" - General memories

### Entity Relationships
The system tracks relationships between entities:
- People and their organizations
- Projects and participants
- Concepts and related topics

### Memory Importance
Memories are scored by importance (0.0-1.0):
- 1.0 = Critical/System level
- 0.7-0.9 = Important facts
- 0.4-0.6 = Standard memories
- 0.1-0.3 = Minor details

## Next Steps

1. Start a new Claude Desktop conversation
2. Test with: "Show me my memory database statistics"
3. Begin building your personal knowledge base!

---

**Note:** The memory service persists across all your Claude Desktop conversations, building a continuous knowledge base about you and your work.