#!/usr/bin/env python3
"""
FastAPI Server with Multi-Tenant Support
Production-ready REST API for Memory Service with complete tenant isolation
"""

import asyncio
import json
import logging
import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Union

from dotenv import load_dotenv
from fastapi import (
    Depends,
    FastAPI,
    HTTPException,
    Query,
    Request,
    Response,
    Security,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from core.multi_tenant_memory_core import MultiTenantMemoryCore
from models.models import Entity, Memory
# Use simplified auth for now
from api.simple_auth import get_current_user

# These will be implemented later
class AuthenticationError(Exception):
    pass

class RateLimitExceeded(Exception):
    def __init__(self, message, retry_after=60):
        super().__init__(message)
        self.retry_after = retry_after

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# Security
security = HTTPBearer()


# Request/Response Models
class HealthResponse(BaseModel):
    status: str = "healthy"
    timestamp: str
    version: str = "1.0.0"
    database: str = "connected"


class ErrorResponse(BaseModel):
    error: Dict[str, Any]


class CreateEntityRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    entity_type: str = Field(default="person")
    person_type: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    company: Optional[str] = None
    title: Optional[str] = None
    contact_info: Optional[Dict[str, Any]] = None
    description: Optional[str] = None
    notes: Optional[str] = None
    tags: Optional[List[str]] = None
    metadata: Optional[Dict[str, Any]] = None


class UpdateEntityRequest(BaseModel):
    name: Optional[str] = None
    entity_type: Optional[str] = None
    person_type: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    company: Optional[str] = None
    title: Optional[str] = None
    contact_info: Optional[Dict[str, Any]] = None
    description: Optional[str] = None
    notes: Optional[str] = None
    tags: Optional[List[str]] = None
    metadata: Optional[Dict[str, Any]] = None
    active: Optional[bool] = None


class CreateMemoryRequest(BaseModel):
    entity_id: Optional[str] = None
    memory_type: str = Field(default="interaction")
    title: str = Field(..., min_length=1)
    content: str = Field(..., min_length=1)
    description: Optional[str] = None
    details: Optional[str] = None
    importance: float = Field(default=0.5, ge=0, le=1)
    context: Optional[str] = None
    tags: Optional[List[str]] = None
    metadata: Optional[Dict[str, Any]] = None


class UpdateMemoryRequest(BaseModel):
    memory_type: Optional[str] = None
    description: Optional[str] = None
    details: Optional[str] = None
    importance: Optional[float] = Field(default=None, ge=0, le=1)
    context: Optional[str] = None
    tags: Optional[List[str]] = None
    metadata: Optional[Dict[str, Any]] = None


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1)
    entity_types: Optional[List[str]] = None
    memory_types: Optional[List[str]] = None
    limit: int = Field(default=10, ge=1, le=100)
    offset: int = Field(default=0, ge=0)


class BatchOperationRequest(BaseModel):
    operations: List[Dict[str, Any]]
    transaction: bool = Field(default=True)


class UsageStatsResponse(BaseModel):
    user_id: str
    period: str
    api_calls: int
    entities_count: int
    memories_count: int
    storage_bytes: int
    tokens_used: int


# Lifespan manager for startup/shutdown
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Handle startup and shutdown events"""
    # Startup
    logger.info("Starting Memory Service API...")

    # Initialize database connection
    database_url = os.getenv("DATABASE_URL", "")
    auth_token = os.getenv("DATABASE_AUTH_TOKEN", "")

    if not database_url or not auth_token:
        logger.error("Missing database configuration")
        raise ValueError("DATABASE_URL and DATABASE_AUTH_TOKEN must be set")

    app.state.memory_core = MultiTenantMemoryCore(
        database_url=database_url,
        auth_token=auth_token,
        connection_pool_size=int(os.getenv("DB_POOL_SIZE", "10"))
    )

    await app.state.memory_core.initialize()
    logger.info("Database initialized successfully")

    # Initialize WebSocket connections tracker
    app.state.websocket_connections = {}

    yield

    # Shutdown
    logger.info("Shutting down Memory Service API...")

    # Close all WebSocket connections
    for user_id, connections in app.state.websocket_connections.items():
        for ws in connections:
            try:
                await ws.close()
            except:
                pass

    # Close database connections
    await app.state.memory_core.close()
    logger.info("Shutdown complete")


# Create FastAPI app
app = FastAPI(
    title="Memory Service API",
    description="Multi-tenant memory management system with complete data isolation",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json"
)

# Add middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ORIGINS", "*").split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(GZipMiddleware, minimum_size=1000)


# Custom exception handler
@app.exception_handler(AuthenticationError)
async def authentication_exception_handler(request: Request, exc: AuthenticationError):
    return JSONResponse(
        status_code=status.HTTP_401_UNAUTHORIZED,
        content={"error": {"code": "AUTH_ERROR", "message": str(exc)}}
    )


@app.exception_handler(RateLimitExceeded)
async def rate_limit_exception_handler(request: Request, exc: RateLimitExceeded):
    return JSONResponse(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        content={
            "error": {
                "code": "RATE_LIMIT_EXCEEDED",
                "message": str(exc),
                "retry_after": exc.retry_after
            }
        },
        headers={"Retry-After": str(exc.retry_after)}
    )


# Dependency to get memory core
def get_memory_core(request: Request) -> MultiTenantMemoryCore:
    return request.app.state.memory_core


# Health check endpoint
@app.get("/health", response_model=HealthResponse, tags=["System"])
async def health_check(memory_core: MultiTenantMemoryCore = Depends(get_memory_core)):
    """Check service health status"""
    try:
        # Test database connection
        await memory_core.ping()
        db_status = "connected"
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        db_status = "disconnected"

    return HealthResponse(
        status="healthy" if db_status == "connected" else "degraded",
        timestamp=datetime.utcnow().isoformat(),
        database=db_status
    )


# Metrics endpoint
@app.get("/metrics", tags=["System"])
async def get_metrics(memory_core: MultiTenantMemoryCore = Depends(get_memory_core)):
    """Get service metrics (Prometheus format)"""
    metrics = await memory_core.get_metrics()
    return Response(content=metrics, media_type="text/plain")


# Entity endpoints
@app.post("/api/v1/entities", status_code=status.HTTP_201_CREATED, tags=["Entities"])
async def create_entity(
    request: CreateEntityRequest,
    user_id: str = Depends(get_current_user),
    memory_core: MultiTenantMemoryCore = Depends(get_memory_core)
):
    """Create a new entity"""
    try:
        # Convert request to entity dict
        entity_data = request.dict(exclude_none=True)

        # Handle JSON fields
        if request.contact_info:
            entity_data["contact_info"] = json.dumps(request.contact_info)
        if request.tags:
            entity_data["tags"] = json.dumps(request.tags)
        if request.metadata:
            entity_data["metadata"] = json.dumps(request.metadata)

        # Create entity
        entity_id = await memory_core.create_entity(user_id, entity_data)

        # Track usage

        return {"id": entity_id, "message": "Entity created successfully"}

    except Exception as e:
        logger.error(f"Failed to create entity: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/v1/entities", tags=["Entities"])
async def list_entities(
    entity_type: Optional[str] = Query(None),
    active_only: bool = Query(True),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    user_id: str = Depends(get_current_user),
    memory_core: MultiTenantMemoryCore = Depends(get_memory_core)
):
    """List entities for the authenticated user"""
    try:
        entities = await memory_core.get_entities(
            user_id=user_id,
            entity_type=entity_type,
            active_only=active_only,
            limit=limit,
            offset=offset
        )

        # Track usage

        return {"entities": entities, "count": len(entities)}

    except Exception as e:
        logger.error(f"Failed to list entities: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/v1/entities/{entity_id}", tags=["Entities"])
async def get_entity(
    entity_id: int,
    user_id: str = Depends(get_current_user),
    memory_core: MultiTenantMemoryCore = Depends(get_memory_core)
):
    """Get a specific entity"""
    try:
        entity = await memory_core.get_entity(user_id, entity_id)

        if not entity:
            raise HTTPException(status_code=404, detail="Entity not found")

        # Track usage

        return entity

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get entity: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.put("/api/v1/entities/{entity_id}", tags=["Entities"])
async def update_entity(
    entity_id: int,
    request: UpdateEntityRequest,
    user_id: str = Depends(get_current_user),
    memory_core: MultiTenantMemoryCore = Depends(get_memory_core)
):
    """Update an entity"""
    try:
        # Convert request to update dict
        update_data = request.dict(exclude_none=True)

        # Handle JSON fields
        if "contact_info" in update_data and update_data["contact_info"]:
            update_data["contact_info"] = json.dumps(update_data["contact_info"])
        if "tags" in update_data and update_data["tags"]:
            update_data["tags"] = json.dumps(update_data["tags"])
        if "metadata" in update_data and update_data["metadata"]:
            update_data["metadata"] = json.dumps(update_data["metadata"])

        # Update entity
        success = await memory_core.update_entity(user_id, entity_id, update_data)

        if not success:
            raise HTTPException(status_code=404, detail="Entity not found")

        # Track usage

        return {"message": "Entity updated successfully"}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to update entity: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/v1/entities/{entity_id}", tags=["Entities"])
async def delete_entity(
    entity_id: int,
    user_id: str = Depends(get_current_user),
    memory_core: MultiTenantMemoryCore = Depends(get_memory_core)
):
    """Delete an entity (soft delete)"""
    try:
        success = await memory_core.delete_entity(user_id, entity_id)

        if not success:
            raise HTTPException(status_code=404, detail="Entity not found")

        # Track usage

        return {"message": "Entity deleted successfully"}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to delete entity: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# Memory endpoints
@app.post("/api/v1/memories", status_code=status.HTTP_201_CREATED, tags=["Memories"])
async def create_memory(
    request: CreateMemoryRequest,
    user_id: str = Depends(get_current_user),
    memory_core: MultiTenantMemoryCore = Depends(get_memory_core)
):
    """Create a new memory"""
    try:
        # Convert request to memory dict
        memory_data = request.dict(exclude_none=True)

        # Handle JSON fields
        if request.tags:
            memory_data["tags"] = json.dumps(request.tags)
        if request.metadata:
            memory_data["metadata"] = json.dumps(request.metadata)

        # Create memory
        memory_id = await memory_core.create_memory(user_id, memory_data)

        # Track usage

        return {"id": memory_id, "message": "Memory created successfully"}

    except Exception as e:
        logger.error(f"Failed to create memory: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/v1/memories", tags=["Memories"])
async def list_memories(
    entity_id: Optional[int] = Query(None),
    memory_type: Optional[str] = Query(None),
    min_importance: Optional[float] = Query(None, ge=0, le=1),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    user_id: str = Depends(get_current_user),
    memory_core: MultiTenantMemoryCore = Depends(get_memory_core)
):
    """List memories for the authenticated user"""
    try:
        memories = await memory_core.get_memories(
            user_id=user_id,
            entity_id=entity_id,
            memory_type=memory_type,
            min_importance=min_importance,
            limit=limit,
            offset=offset
        )

        # Track usage

        return {"memories": memories, "count": len(memories)}

    except Exception as e:
        logger.error(f"Failed to list memories: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/v1/memories/{memory_id}", tags=["Memories"])
async def get_memory(
    memory_id: int,
    user_id: str = Depends(get_current_user),
    memory_core: MultiTenantMemoryCore = Depends(get_memory_core)
):
    """Get a specific memory"""
    try:
        memory = await memory_core.get_memory(user_id, memory_id)

        if not memory:
            raise HTTPException(status_code=404, detail="Memory not found")

        # Track usage

        return memory

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get memory: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.put("/api/v1/memories/{memory_id}", tags=["Memories"])
async def update_memory(
    memory_id: int,
    request: UpdateMemoryRequest,
    user_id: str = Depends(get_current_user),
    memory_core: MultiTenantMemoryCore = Depends(get_memory_core)
):
    """Update a memory"""
    try:
        # Convert request to update dict
        update_data = request.dict(exclude_none=True)

        # Handle JSON fields
        if "tags" in update_data and update_data["tags"]:
            update_data["tags"] = json.dumps(update_data["tags"])
        if "metadata" in update_data and update_data["metadata"]:
            update_data["metadata"] = json.dumps(update_data["metadata"])

        # Update memory
        success = await memory_core.update_memory(user_id, memory_id, update_data)

        if not success:
            raise HTTPException(status_code=404, detail="Memory not found")

        # Track usage

        return {"message": "Memory updated successfully"}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to update memory: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/v1/memories/{memory_id}", tags=["Memories"])
async def delete_memory(
    memory_id: int,
    user_id: str = Depends(get_current_user),
    memory_core: MultiTenantMemoryCore = Depends(get_memory_core)
):
    """Delete a memory"""
    try:
        success = await memory_core.delete_memory(user_id, memory_id)

        if not success:
            raise HTTPException(status_code=404, detail="Memory not found")

        # Track usage

        return {"message": "Memory deleted successfully"}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to delete memory: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# Search endpoint
@app.post("/api/v1/search", tags=["Search"])
async def search(
    request: SearchRequest,
    user_id: str = Depends(get_current_user),
    memory_core: MultiTenantMemoryCore = Depends(get_memory_core)
):
    """Search across entities and memories"""
    try:
        results = await memory_core.search(
            user_id=user_id,
            query=request.query,
            entity_types=request.entity_types,
            memory_types=request.memory_types,
            limit=request.limit,
            offset=request.offset
        )

        # Track usage

        return results

    except Exception as e:
        logger.error(f"Search failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# Batch operations endpoint
@app.post("/api/v1/batch", tags=["Batch"])
async def batch_operations(
    request: BatchOperationRequest,
    user_id: str = Depends(get_current_user),
    memory_core: MultiTenantMemoryCore = Depends(get_memory_core)
):
    """Execute batch operations with optional transaction support"""
    try:
        results = await memory_core.execute_batch(
            user_id=user_id,
            operations=request.operations,
            transaction=request.transaction
        )

        # Track usage removed

        return {"results": results}

    except Exception as e:
        logger.error(f"Batch operation failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# Usage statistics endpoint
@app.get("/api/v1/usage", response_model=UsageStatsResponse, tags=["Usage"])
async def get_usage_stats(
    period: str = Query("month", regex="^(day|week|month|year)$"),
    user_id: str = Depends(get_current_user),
    memory_core: MultiTenantMemoryCore = Depends(get_memory_core)
):
    """Get usage statistics for the authenticated user"""
    try:
        stats = await memory_core.get_usage_stats(user_id, period)
        return UsageStatsResponse(**stats)

    except Exception as e:
        logger.error(f"Failed to get usage stats: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# WebSocket endpoint for real-time updates
@app.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    token: str = Query(...),
    memory_core: MultiTenantMemoryCore = Depends(get_memory_core)
):
    """WebSocket connection for real-time updates"""
    user_id = None
    try:
        # Authenticate WebSocket connection
        # For now, just use the token directly as user_id (simplified)
        user_id = token  # In production, validate the token properly

        await websocket.accept()
        logger.info(f"WebSocket connected for user: {user_id}")

        # Track connection
        if user_id not in websocket.app.state.websocket_connections:
            websocket.app.state.websocket_connections[user_id] = set()
        websocket.app.state.websocket_connections[user_id].add(websocket)

        # Send initial connection message
        await websocket.send_json({
            "type": "connected",
            "timestamp": datetime.utcnow().isoformat()
        })

        # Handle messages
        while True:
            data = await websocket.receive_json()

            # Process different message types
            if data.get("type") == "ping":
                await websocket.send_json({"type": "pong"})

            elif data.get("type") == "subscribe":
                # Subscribe to specific events
                events = data.get("events", [])
                await memory_core.subscribe_to_events(user_id, events, websocket)

            elif data.get("type") == "unsubscribe":
                # Unsubscribe from events
                events = data.get("events", [])
                await memory_core.unsubscribe_from_events(user_id, events, websocket)

    except WebSocketDisconnect:
        logger.info(f"WebSocket disconnected for user: {user_id}")
    except Exception as e:
        logger.error(f"WebSocket error: {e}")
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
    finally:
        # Clean up connection
        if user_id and user_id in websocket.app.state.websocket_connections:
            websocket.app.state.websocket_connections[user_id].discard(websocket)
            if not websocket.app.state.websocket_connections[user_id]:
                del websocket.app.state.websocket_connections[user_id]


# Server-Sent Events endpoint for streaming updates
@app.get("/api/v1/stream", tags=["Streaming"])
async def stream_updates(
    user_id: str = Depends(get_current_user),
    memory_core: MultiTenantMemoryCore = Depends(get_memory_core)
):
    """Stream updates using Server-Sent Events"""
    async def event_generator():
        """Generate SSE events"""
        try:
            # Send initial connection event
            yield f"data: {json.dumps({'type': 'connected', 'timestamp': datetime.utcnow().isoformat()})}\n\n"

            # Subscribe to user's events
            event_queue = await memory_core.create_event_queue(user_id)

            while True:
                # Get next event with timeout
                try:
                    event = await asyncio.wait_for(event_queue.get(), timeout=30)
                    yield f"data: {json.dumps(event)}\n\n"
                except asyncio.TimeoutError:
                    # Send keepalive
                    yield f"data: {json.dumps({'type': 'keepalive'})}\n\n"

        except Exception as e:
            logger.error(f"SSE stream error: {e}")
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"
        }
    )


# Export data endpoint
@app.get("/api/v1/export", tags=["Data Management"])
async def export_data(
    format: str = Query("json", regex="^(json|csv|sqlite)$"),
    user_id: str = Depends(get_current_user),
    memory_core: MultiTenantMemoryCore = Depends(get_memory_core)
):
    """Export all user data (GDPR compliance)"""
    try:
        export_data = await memory_core.export_user_data(user_id, format)

        # Track usage

        # Set appropriate content type
        content_types = {
            "json": "application/json",
            "csv": "text/csv",
            "sqlite": "application/x-sqlite3"
        }

        return Response(
            content=export_data,
            media_type=content_types.get(format, "application/octet-stream"),
            headers={
                "Content-Disposition": f"attachment; filename=memory_export_{user_id}_{datetime.now().strftime('%Y%m%d')}.{format}"
            }
        )

    except Exception as e:
        logger.error(f"Export failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# Import data endpoint
@app.post("/api/v1/import", tags=["Data Management"])
async def import_data(
    request: Request,
    user_id: str = Depends(get_current_user),
    memory_core: MultiTenantMemoryCore = Depends(get_memory_core)
):
    """Import user data from export"""
    try:
        # Read uploaded data
        content = await request.body()

        # Import data
        result = await memory_core.import_user_data(user_id, content)

        # Track usage

        return {"message": "Data imported successfully", "statistics": result}

    except Exception as e:
        logger.error(f"Import failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "fastapi_server:app",
        host="0.0.0.0",
        port=int(os.getenv("API_PORT", "8000")),
        reload=bool(os.getenv("DEBUG", False)),
        log_level="info"
    )