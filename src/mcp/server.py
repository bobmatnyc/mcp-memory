#!/usr/bin/env python3
"""
MCP (Model Context Protocol) Server for Memory Service
Implements JSON-RPC 2.0 over stdio for AI assistant integration
"""

import asyncio
import json
import logging
import os
import signal
import sys
from typing import Any, Dict, Optional
from pathlib import Path

# Handle both module and script execution
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).parent.parent.parent))
    from src.core.multi_tenant_memory_core import MultiTenantMemoryCore
    from src.core.buffer import MemoryBuffer, BufferItem, BufferItemStatus
    from src.core.writer import AsyncMemoryWriter
    from src.models.models import (
        Entity,
        Memory,
        User,
        validate_entity_type,
        validate_importance,
        validate_memory_type,
    )
else:
    from ..core.multi_tenant_memory_core import MultiTenantMemoryCore
    from ..core.buffer import MemoryBuffer, BufferItem, BufferItemStatus
    from ..core.writer import AsyncMemoryWriter
    from ..models.models import (
        Entity,
        Memory,
        User,
        validate_entity_type,
        validate_importance,
        validate_memory_type,
    )

# Configure logging based on environment
debug_enabled = os.environ.get('MCP_DEBUG', '0') == '1'
log_level = logging.DEBUG if debug_enabled else logging.WARNING
logging.basicConfig(
    level=log_level,
    stream=sys.stderr,
    format='[MCP] %(levelname)s: %(message)s' if debug_enabled else '%(message)s'
)
logger = logging.getLogger(__name__)


class MCPServer:
    """MCP server implementation for memory service"""

    def __init__(self, database_url: str = None, auth_token: str = None, enable_buffer: bool = True,
                 default_user_email: str = "bob@matsuoka.com"):
        """
        Initialize MCP server

        Args:
            database_url: Database URL (defaults to env var TURSO_URL)
            auth_token: Auth token (defaults to env var TURSO_AUTH_TOKEN)
            enable_buffer: Enable buffered writes (default: True)
            default_user_email: Default user email for local MCP usage
        """
        # Get credentials from env if not provided
        self.database_url = database_url or os.getenv('TURSO_URL')
        self.auth_token = auth_token or os.getenv('TURSO_AUTH_TOKEN')

        if not self.database_url or not self.auth_token:
            raise ValueError("Database URL and auth token required (set TURSO_URL and TURSO_AUTH_TOKEN)")

        self.memory_core = MultiTenantMemoryCore(self.database_url, self.auth_token)
        self.default_user_email = default_user_email
        self.current_user_id = None
        self.initialized = False
        self.server_info = {
            "name": "Memory Service",
            "version": "1.0.0"
        }

        # Initialize buffer system if enabled
        self.enable_buffer = enable_buffer
        self.buffer = None
        self.writer = None
        self.writer_tasks = []

        if self.enable_buffer:
            self.buffer = MemoryBuffer()
            self.writer = AsyncMemoryWriter(self.buffer, self.memory_core)

    async def initialize_server(self):
        """Initialize the MCP server and database"""
        if not self.initialized:
            success = await self.memory_core.initialize_database()
            if success:
                self.initialized = True
                logger.info("Server initialized successfully")

                # Ensure default user exists
                user_info = await self.memory_core.get_or_create_user_by_email(self.default_user_email)
                self.current_user_id = user_info["id"]
                logger.info(f"Using user: {self.default_user_email} (ID: {self.current_user_id})")

                # Restore buffer from persistence and start writer
                if self.enable_buffer:
                    await self.buffer.restore_from_persistence()
                    logger.info(f"Buffer restored with {self.buffer.metrics['queue_depth']} pending items")

                    # Start writer
                    await self.writer.start()
                    logger.info("Buffer writer started")
            else:
                logger.error("Failed to initialize server")
                return False
        return True

    def create_response(self, request_id: Any, result: Any = None, error: Dict = None) -> Dict:
        """Create a JSON-RPC 2.0 response"""
        response = {
            "jsonrpc": "2.0",
            "id": request_id
        }

        if error:
            response["error"] = error
        else:
            response["result"] = result

        logger.debug(f"Response: {response}")
        return response

    def create_error(self, code: int, message: str, data: Any = None) -> Dict:
        """Create a JSON-RPC 2.0 error object"""
        error = {
            "code": code,
            "message": message
        }
        if data is not None:
            error["data"] = data
        return error

    async def handle_initialize(self, request: Dict) -> Dict:
        """Handle MCP initialize request"""
        try:
            if not await self.initialize_server():
                return self.create_response(
                    request.get("id"),
                    error=self.create_error(-32603, "Server initialization failed")
                )

            result = {
                "protocolVersion": "2024-11-05",
                "serverInfo": self.server_info,
                "capabilities": {
                    "tools": {
                        "listChanged": True
                    }
                }
            }

            return self.create_response(request.get("id"), result)

        except Exception as e:
            logger.error(f"Initialize error: {e}")
            return self.create_response(
                request.get("id"),
                error=self.create_error(-32603, f"Initialize error: {str(e)}")
            )

    async def handle_tools_list(self, request: Dict) -> Dict:
        """Handle tools/list request"""
        try:
            tools_info = [
                {
                    "name": "memory_add",
                    "description": "Add new memory to database with tier support (SYSTEM, LEARNED, MEMORY)",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "title": {"type": "string", "description": "Memory title"},
                            "content": {"type": "string", "description": "Memory content"},
                            "memory_type": {"type": "string", "description": "Memory type (interaction, learned, system, etc.)"},
                            "tier": {"type": "string", "description": "Memory tier (SYSTEM, LEARNED, MEMORY)", "default": "MEMORY"},
                            "entity_id": {"type": "string", "description": "Associated entity ID"},
                            "importance": {"type": "number", "description": "Importance score (0.0-1.0)", "default": 0.5},
                            "tags": {"type": "array", "items": {"type": "string"}},
                            "metadata": {"type": "object", "properties": {}, "additionalProperties": True}
                        },
                        "required": ["title", "content"],
                        "additionalProperties": False
                    }
                },
                {
                    "name": "memory_search",
                    "description": "Search memories by query with tier filtering",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string", "description": "Search query"},
                            "memory_type": {"type": "string", "description": "Memory type filter"},
                            "tier": {"type": "string", "description": "Memory tier filter (SYSTEM, LEARNED, MEMORY)"},
                            "entity_id": {"type": "string", "description": "Entity ID filter"},
                            "limit": {"type": "integer", "description": "Max results", "default": 10}
                        },
                        "required": ["query"],
                        "additionalProperties": False
                    }
                },
                {
                    "name": "memory_delete",
                    "description": "Delete memory by ID",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "memory_id": {"type": "string", "description": "Memory ID to delete"}
                        },
                        "required": ["memory_id"],
                        "additionalProperties": False
                    }
                },
                {
                    "name": "memory_get_tiered",
                    "description": "Get memories organized by tier (SYSTEM, LEARNED, MEMORY)",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "entity_id": {"type": "string", "description": "Entity ID filter"},
                            "limit_per_tier": {"type": "integer", "description": "Max memories per tier", "default": 10}
                        },
                        "additionalProperties": False
                    }
                },
                {
                    "name": "entity_create",
                    "description": "Create new entity",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string", "description": "Entity name"},
                            "entity_type": {"type": "string", "description": "Entity type (person, organization, project, etc.)", "default": "person"},
                            "person_type": {"type": "string", "description": "Person type (if entity is person)"},
                            "company": {"type": "string", "description": "Company name"},
                            "title": {"type": "string", "description": "Job title"},
                            "description": {"type": "string", "description": "Description"},
                            "notes": {"type": "string", "description": "Notes"},
                            "contact_info": {"type": "object", "properties": {}, "additionalProperties": True, "description": "Contact information"},
                            "tags": {"type": "array", "items": {"type": "string"}}
                        },
                        "required": ["name"],
                        "additionalProperties": False
                    }
                },
                {
                    "name": "entity_search",
                    "description": "Search entities by query",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string", "description": "Search query"},
                            "entity_type": {"type": "string", "description": "Entity type filter"},
                            "limit": {"type": "integer", "description": "Max results", "default": 10}
                        },
                        "required": ["query"],
                        "additionalProperties": False
                    }
                },
                {
                    "name": "entity_update",
                    "description": "Update entity fields",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "entity_id": {"type": "string", "description": "Entity ID to update"},
                            "updates": {"type": "object", "description": "Fields to update", "additionalProperties": True}
                        },
                        "required": ["entity_id", "updates"],
                        "additionalProperties": False
                    }
                },
                {
                    "name": "get_statistics",
                    "description": "Get database statistics including tier distribution",
                    "inputSchema": {
                        "type": "object",
                        "properties": {},
                        "additionalProperties": False
                    }
                },
                {
                    "name": "memory_status",
                    "description": "Get buffer and write status",
                    "inputSchema": {
                        "type": "object",
                        "properties": {},
                        "additionalProperties": False
                    }
                },
                {
                    "name": "buffer_metrics",
                    "description": "Get detailed buffer metrics",
                    "inputSchema": {
                        "type": "object",
                        "properties": {},
                        "additionalProperties": False
                    }
                }
            ]

            return self.create_response(request.get("id"), {"tools": tools_info})

        except Exception as e:
            logger.error(f"Tools list error: {e}")
            return self.create_response(
                request.get("id"),
                error=self.create_error(-32603, f"Tools list error: {str(e)}")
            )

    async def handle_tools_call(self, request: Dict) -> Dict:
        """Handle tools/call request"""
        try:
            params = request.get("params", {})
            tool_name = params.get("name")
            tool_args = params.get("arguments", {})

            logger.debug(f"Tool call: {tool_name} with args: {tool_args}")

            # Route to appropriate handler
            if tool_name == "memory_add":
                result = await self.handle_memory_add(**tool_args)
            elif tool_name == "memory_search":
                result = await self.handle_memory_search(**tool_args)
            elif tool_name == "memory_delete":
                result = await self.handle_memory_delete(**tool_args)
            elif tool_name == "memory_get_tiered":
                result = await self.handle_memory_get_tiered(**tool_args)
            elif tool_name == "entity_create":
                result = await self.handle_entity_create(**tool_args)
            elif tool_name == "entity_search":
                result = await self.handle_entity_search(**tool_args)
            elif tool_name == "entity_update":
                result = await self.handle_entity_update(**tool_args)
            elif tool_name == "get_statistics":
                result = await self.handle_get_statistics()
            elif tool_name == "memory_status":
                result = await self.handle_memory_status()
            elif tool_name == "buffer_metrics":
                result = await self.handle_buffer_metrics()
            else:
                return self.create_response(
                    request.get("id"),
                    error=self.create_error(-32601, f"Unknown tool: {tool_name}")
                )

            # Format response
            response_data = {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(result, indent=2, default=str)
                    }
                ]
            }

            return self.create_response(request.get("id"), response_data)

        except Exception as e:
            logger.error(f"Tool call error: {e}")
            return self.create_response(
                request.get("id"),
                error=self.create_error(-32603, f"Tool call error: {str(e)}")
            )

    async def handle_memory_add(self, title: str, content: str, **kwargs) -> Dict:
        """Add new memory"""
        try:
            memory_type = validate_memory_type(kwargs.get('memory_type', 'interaction'))
            tier = kwargs.get('tier', 'MEMORY')
            importance = validate_importance(kwargs.get('importance', 0.5))

            memory_data = {
                "entity_id": kwargs.get('entity_id'),
                "memory_type": memory_type,
                "title": title,
                "content": content,
                "tier": tier,
                "importance": importance,
                "tags": kwargs.get('tags'),
                "metadata": kwargs.get('metadata')
            }

            # If buffer is enabled, add to buffer for async processing
            if self.enable_buffer:
                buffer_id = await self.buffer.add(memory_data)
                logger.debug(f"Memory added to buffer: {buffer_id}")

                return {
                    "success": True,
                    "buffer_id": buffer_id,
                    "message": f"Memory queued for {tier} tier (buffer_id: {buffer_id})",
                    "buffered": True
                }
            else:
                # Direct write to database (original behavior)
                memory = Memory(
                    entity_id=memory_data['entity_id'],
                    memory_type=memory_data['memory_type'],
                    title=memory_data['title'],
                    content=memory_data['content'],
                    importance=memory_data['importance'],
                    tags=json.dumps(memory_data['tags']) if memory_data['tags'] else None,
                    metadata=json.dumps(memory_data['metadata']) if memory_data['metadata'] else None
                )

                # Create memory with user context
                memory_id = await self.memory_core.create_memory(
                    self.current_user_id,
                    {
                        "entity_id": memory_data['entity_id'],
                        "memory_type": memory_data['memory_type'],
                        "description": memory_data['title'],
                        "details": memory_data['content'],
                        "importance": memory_data['importance'],
                        "tags": json.dumps(memory_data['tags']) if memory_data['tags'] else None,
                        "metadata": json.dumps(memory_data['metadata']) if memory_data['metadata'] else None
                    }
                )

                if memory_id:
                    return {
                        "success": True,
                        "memory_id": memory_id,
                        "message": f"Memory added to {tier} tier",
                        "buffered": False
                    }
                else:
                    return {"success": False, "error": "Failed to add memory"}

        except Exception as e:
            logger.error(f"Memory add error: {e}")
            return {"success": False, "error": str(e)}

    async def handle_memory_search(self, query: str, **kwargs) -> Dict:
        """Search memories"""
        try:
            # Search memories with user context
            search_result = await self.memory_core.search(
                self.current_user_id,
                query,
                memory_types=[kwargs.get('memory_type')] if kwargs.get('memory_type') else None,
                limit=kwargs.get('limit', 10)
            )

            return {
                "success": True,
                "memories": search_result.get("memories", []),
                "entities": search_result.get("entities", []),
                "total": search_result.get("total", 0)
            }

        except Exception as e:
            logger.error(f"Memory search error: {e}")
            return {"success": False, "error": str(e)}

    async def handle_memory_delete(self, memory_id: str) -> Dict:
        """Delete memory"""
        try:
            success = await self.memory_core.delete_memory(self.current_user_id, int(memory_id))
            return {
                "success": success,
                "message": f"Memory {memory_id} deleted" if success else "Memory not found"
            }

        except Exception as e:
            logger.error(f"Memory delete error: {e}")
            return {"success": False, "error": str(e)}

    async def handle_memory_get_tiered(self, **kwargs) -> Dict:
        """Get memories organized by tier"""
        try:
            # Get memories for user and organize by tier
            search_result = await self.memory_core.search(
                self.current_user_id,
                "",  # empty query to get all
                limit=kwargs.get('limit_per_tier', 10) * 3  # Get memories for all tiers
            )

            # Organize memories by tier based on memory_type
            tiered = {"SYSTEM": [], "LEARNED": [], "MEMORY": []}
            for mem in search_result.get("memories", []):
                memory_type = mem.get("memory_type", "MEMORY").upper()
                if memory_type in tiered:
                    tiered[memory_type].append(mem)
                else:
                    tiered["MEMORY"].append(mem)

            return {
                "success": True,
                "tiers": tiered,
                "counts": {tier: len(mems) for tier, mems in tiered.items()}
            }

        except Exception as e:
            logger.error(f"Get tiered memories error: {e}")
            return {"success": False, "error": str(e)}

    async def handle_entity_create(self, name: str, **kwargs) -> Dict:
        """Create entity"""
        try:
            # Create entity with user context
            entity_id = await self.memory_core.create_entity(
                self.current_user_id,
                {
                    "name": name,
                    "entity_type": kwargs.get('entity_type', 'person'),
                    "person_type": kwargs.get('person_type'),
                    "company": kwargs.get('company'),
                    "title": kwargs.get('title'),
                    "description": kwargs.get('description'),
                    "notes": kwargs.get('notes'),
                    "contact_info": json.dumps(kwargs.get('contact_info')) if kwargs.get('contact_info') else None,
                    "tags": json.dumps(kwargs.get('tags')) if kwargs.get('tags') else None
                }
            )

            # Check if entity was created
            if entity_id:
                return {
                    "success": True,
                    "entity_id": entity_id,
                    "message": f"Entity '{name}' created"
                }
            else:
                return {
                    "success": False,
                    "error": "Failed to create entity",
                    "message": "Database operation failed"
                }

        except Exception as e:
            logger.error(f"Entity create handler error: {e}", exc_info=True)
            return {"success": False, "error": str(e), "message": "Internal server error"}

    async def handle_entity_search(self, query: str, **kwargs) -> Dict:
        """Search entities"""
        try:
            result = await self.memory_core.search(
                self.current_user_id,
                query,
                entity_types=[kwargs.get('entity_type')] if kwargs.get('entity_type') else None,
                limit=kwargs.get('limit', 10)
            )

            # Return search results
            entities = result.get("entities", [])
            return {
                "success": True,
                "entities": entities,
                "count": len(entities),
                "message": f"Found {len(entities)} entities"
            }

        except Exception as e:
            logger.error(f"Entity search handler error: {e}", exc_info=True)
            return {"success": False, "error": str(e), "message": "Internal server error"}

    async def handle_entity_update(self, entity_id: str, updates: Dict) -> Dict:
        """Update entity"""
        try:
            result = await self.memory_core.update_entity(
                self.current_user_id,
                int(entity_id),
                updates
            )

            # Check MCPToolResult success field
            if result.success:
                return {
                    "success": True,
                    "entity": result.data,
                    "message": result.message or f"Entity {entity_id} updated"
                }
            else:
                logger.error(f"Entity update failed for {entity_id}: {result.error}")
                return {
                    "success": False,
                    "error": result.error or "Entity not found or update failed",
                    "message": result.message or "Database operation failed"
                }

        except Exception as e:
            logger.error(f"Entity update handler error: {e}", exc_info=True)
            return {"success": False, "error": str(e), "message": "Internal server error"}

    async def handle_get_statistics(self) -> Dict:
        """Get statistics"""
        try:
            stats = await self.memory_core.get_usage_stats(self.current_user_id)
            return {
                "success": True,
                "statistics": stats
            }

        except Exception as e:
            logger.error(f"Get statistics error: {e}")
            return {"success": False, "error": str(e)}

    async def handle_memory_status(self) -> Dict:
        """Get buffer and write status"""
        try:
            if not self.enable_buffer:
                return {
                    "success": True,
                    "buffer_enabled": False,
                    "message": "Buffer is disabled"
                }

            status = await self.buffer.get_status()
            circuit_state = self.writer.circuit_breaker.state if self.writer else "unknown"

            return {
                "success": True,
                "buffer_enabled": True,
                "circuit_breaker": circuit_state,
                "pending_count": status['pending_count'],
                "retry_count": status['retry_count'],
                "processing": status['processing_count'],
                "completed_recent": len(self.buffer.completed_items),
                "failed_recent": len(self.buffer.failed_items),
                "writer_running": self.writer.running if self.writer else False
            }

        except Exception as e:
            logger.error(f"Memory status error: {e}")
            return {"success": False, "error": str(e)}

    async def handle_buffer_metrics(self) -> Dict:
        """Get detailed buffer metrics"""
        try:
            if not self.enable_buffer:
                return {
                    "success": True,
                    "buffer_enabled": False,
                    "message": "Buffer is disabled"
                }

            metrics = await self.buffer.get_metrics()

            # Add recent failures for debugging
            recent_failures = []
            for item in list(self.buffer.failed_items)[-5:]:  # Last 5 failures
                recent_failures.append({
                    "id": item.id,
                    "title": item.memory_data.get('title', 'Unknown'),
                    "error": item.last_error,
                    "attempts": item.attempts,
                    "timestamp": item.timestamp
                })

            return {
                "success": True,
                "metrics": metrics,
                "recent_failures": recent_failures,
                "buffer_size": self.buffer.max_size,
                "persist_path": str(self.buffer.persist_path)
            }

        except Exception as e:
            logger.error(f"Buffer metrics error: {e}")
            return {"success": False, "error": str(e)}

    async def process_request(self, request: Dict) -> Optional[Dict]:
        """Process a JSON-RPC request"""
        try:
            method = request.get("method")
            request_id = request.get("id")

            logger.debug(f"Processing: {method} (id: {request_id})")

            # Handle notifications (no id) - no response
            if "id" not in request or request_id is None:
                logger.debug("Notification received - no response")
                return None

            # Validate JSON-RPC structure
            if request.get("jsonrpc") != "2.0":
                return self.create_response(
                    request_id,
                    error=self.create_error(-32600, "Invalid jsonrpc version")
                )

            # Route methods
            if method == "initialize":
                return await self.handle_initialize(request)
            elif method == "tools/list":
                return await self.handle_tools_list(request)
            elif method == "tools/call":
                return await self.handle_tools_call(request)
            else:
                return self.create_response(
                    request_id,
                    error=self.create_error(-32601, f"Unknown method: {method}")
                )

        except Exception as e:
            logger.error(f"Request processing error: {e}")
            if "id" in request:
                return self.create_response(
                    request.get("id"),
                    error=self.create_error(-32603, f"Internal error: {str(e)}")
                )
            return None

    async def handle_stdio(self):
        """Main stdio handler for MCP protocol"""
        logger.info("MCP server starting on stdio")

        while True:
            try:
                # Read line from stdin
                line = await asyncio.get_event_loop().run_in_executor(
                    None, sys.stdin.readline
                )

                if not line:  # EOF
                    logger.info("EOF received, shutting down")
                    break

                line = line.strip()
                if not line:
                    continue

                logger.debug(f"Received: {line}")

                # Parse JSON request
                try:
                    request = json.loads(line)
                except json.JSONDecodeError as e:
                    error_response = self.create_response(
                        None,
                        error=self.create_error(-32700, f"Parse error: {str(e)}")
                    )
                    print(json.dumps(error_response), flush=True)
                    continue

                # Process request
                response = await self.process_request(request)

                # Send response (if not a notification)
                if response is not None:
                    print(json.dumps(response), flush=True)

            except KeyboardInterrupt:
                logger.info("Keyboard interrupt received")
                break
            except Exception as e:
                logger.error(f"Unexpected error: {e}")
                error_response = self.create_response(
                    None,
                    error=self.create_error(-32603, f"Server error: {str(e)}")
                )
                print(json.dumps(error_response), flush=True)

        # Cleanup
        await self.shutdown()

    async def shutdown(self):
        """Graceful shutdown"""
        logger.info("Shutting down MCP server...")

        # Stop writer if running
        if self.writer:
            await self.writer.stop()

        # Persist buffer state
        if self.buffer:
            await self.buffer.persist()
            logger.info(f"Buffer persisted with {self.buffer.metrics['queue_depth']} pending items")

        # Close database connection
        await self.memory_core.close()
        logger.info("Shutdown complete")


async def main():
    """Main entry point"""
    server = MCPServer()

    # Setup signal handlers for graceful shutdown
    loop = asyncio.get_event_loop()

    def signal_handler(sig):
        logger.info(f"Received signal {sig}")
        asyncio.create_task(server.shutdown())
        loop.stop()

    # Register signal handlers
    for sig in [signal.SIGINT, signal.SIGTERM]:
        loop.add_signal_handler(sig, signal_handler, sig)

    try:
        await server.handle_stdio()
    except KeyboardInterrupt:
        logger.info("Keyboard interrupt received")
    finally:
        await server.shutdown()


if __name__ == "__main__":
    asyncio.run(main())