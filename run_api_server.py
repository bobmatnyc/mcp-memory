#!/usr/bin/env python3
"""
Run the FastAPI multi-tenant memory API server
"""

import sys
import os
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent / "src"))

# Now import and run the server
if __name__ == "__main__":
    from api.fastapi_server import app
    import uvicorn

    # Get config from environment
    host = os.getenv("API_HOST", "0.0.0.0")
    port = int(os.getenv("API_PORT", "8000"))
    reload = os.getenv("API_RELOAD", "false").lower() == "true"

    print(f"Starting Memory API Server on {host}:{port}")
    print("API Documentation: http://localhost:8000/docs")
    print("Health Check: http://localhost:8000/health")

    uvicorn.run(
        "api.fastapi_server:app" if reload else app,
        host=host,
        port=port,
        reload=reload,
        log_level="info"
    )