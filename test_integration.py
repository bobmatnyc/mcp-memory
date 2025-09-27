#!/usr/bin/env python3
"""Test the complete integrated buffered memory system"""

import asyncio
import json
import logging
import os
import sys
from pathlib import Path
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).parent))

# Load environment variables
load_dotenv()

from src.mcp.server import MCPServer

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

async def test_integrated_system():
    """Test the complete system with buffer"""

    # Check for required environment variables
    if not os.getenv('TURSO_URL') or not os.getenv('TURSO_AUTH_TOKEN'):
        logger.warning("Skipping integration test - database credentials not configured")
        logger.info("Set TURSO_URL and TURSO_AUTH_TOKEN environment variables to run this test")
        return False

    logger.info("Starting integrated buffer test...")

    try:
        # Initialize server with buffer enabled
        server = MCPServer(enable_buffer=True)

        # Initialize the server
        success = await server.initialize_server()
        if not success:
            logger.error("Failed to initialize server")
            return False

        logger.info("Server initialized successfully")

        # Test adding memory through buffered system
        result = await server.handle_memory_add(
            title="Buffer Test Memory",
            content="This is a test memory through the buffer system",
            memory_type="interaction",
            tier="MEMORY",
            importance=0.7,
            tags=["test", "buffer"],
            metadata={"test": True, "source": "integration_test"}
        )

        logger.info(f"Add memory result: {json.dumps(result, indent=2)}")

        if not result.get('success'):
            logger.error(f"Failed to add memory: {result.get('error')}")
            return False

        if not result.get('buffered'):
            logger.warning("Memory was not buffered (direct write mode)")

        buffer_id = result.get('buffer_id')
        if buffer_id:
            logger.info(f"Memory buffered with ID: {buffer_id}")

        # Check buffer status
        status = await server.handle_memory_status()
        logger.info(f"Buffer status: {json.dumps(status, indent=2)}")

        # Check buffer metrics
        metrics = await server.handle_buffer_metrics()
        logger.info(f"Buffer metrics: {json.dumps(metrics, indent=2, default=str)}")

        # Wait a bit for the writer to process
        logger.info("Waiting for writer to process...")
        await asyncio.sleep(2)

        # Check status again
        status2 = await server.handle_memory_status()
        logger.info(f"Buffer status after wait: {json.dumps(status2, indent=2)}")

        # Graceful shutdown
        await server.shutdown()
        logger.info("Server shutdown complete")

        return True

    except Exception as e:
        logger.error(f"Integration test failed: {e}", exc_info=True)
        return False

async def main():
    """Main test runner"""
    success = await test_integrated_system()

    if success:
        logger.info("\n✅ Integration test PASSED - Buffer system is working!")
    else:
        logger.error("\n❌ Integration test FAILED - Check the errors above")

    return success

if __name__ == "__main__":
    result = asyncio.run(main())
    sys.exit(0 if result else 1)