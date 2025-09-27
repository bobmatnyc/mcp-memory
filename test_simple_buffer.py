#!/usr/bin/env python3
"""Simple test for buffer functionality"""

import asyncio
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from src.core.buffer import MemoryBuffer

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

async def test_basic():
    """Test basic operations"""
    logger.info("Testing basic buffer operations...")

    buffer = MemoryBuffer()

    # Add items
    ids = []
    for i in range(3):
        id = await buffer.add({'title': f'Test {i}', 'content': f'Content {i}'})
        ids.append(id)
        logger.info(f"Added: {id}")

    # Check status
    status = await buffer.get_status()
    logger.info(f"Status: {status}")

    # Check metrics
    metrics = await buffer.get_metrics()
    logger.info(f"Metrics: {metrics}")

    assert status['pending_count'] == 3, "Should have 3 pending"
    logger.info("✓ Basic test passed")

    # Test persistence
    await buffer.persist()
    logger.info("✓ Persistence test passed")

    # Clean shutdown
    await buffer.close()
    logger.info("✓ Cleanup test passed")

    return True

if __name__ == "__main__":
    result = asyncio.run(test_basic())
    print(f"\n{'SUCCESS' if result else 'FAILED'}")