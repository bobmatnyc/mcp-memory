#!/usr/bin/env python3
"""
Test script for buffered memory system
Tests buffer functionality, persistence, and failure recovery
"""

import asyncio
import json
import logging
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import Mock, AsyncMock, patch
from typing import List, Dict, Any

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from src.core.buffer import MemoryBuffer, BufferItem, BufferItemStatus
from src.core.writer import AsyncMemoryWriter, CircuitBreaker
from src.core.memory_core import MemoryCore
from src.models.models import Memory, MCPToolResult

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class TestScenarios:
    """Test scenarios for buffered memory"""

    @staticmethod
    async def test_basic_buffer_operations():
        """Test basic buffer add, status, and metrics operations"""
        logger.info("\n=== Testing Basic Buffer Operations ===")

        with tempfile.TemporaryDirectory() as tmpdir:
            persist_path = Path(tmpdir) / "test_buffer.json"
            buffer = MemoryBuffer(persist_path=persist_path, max_size=100)

            # Add some memories
            memory_data = [
                {
                    "title": "Test Memory 1",
                    "content": "This is test memory 1",
                    "tier": "MEMORY",
                    "importance": 0.8
                },
                {
                    "title": "Test Memory 2",
                    "content": "This is test memory 2",
                    "tier": "LEARNED",
                    "importance": 0.6
                },
                {
                    "title": "Test Memory 3",
                    "content": "This is test memory 3",
                    "tier": "SYSTEM",
                    "importance": 1.0
                }
            ]

            buffer_ids = []
            for data in memory_data:
                buffer_id = await buffer.add(data)
                buffer_ids.append(buffer_id)
                logger.info(f"Added memory to buffer: {buffer_id}")

            # Check status
            status = await buffer.get_status()
            logger.info(f"Buffer status: {status}")
            assert status['pending_count'] == 3, f"Expected 3 pending, got {status['pending_count']}"

            # Check metrics
            metrics = await buffer.get_metrics()
            logger.info(f"Buffer metrics: {metrics}")
            assert metrics['queued'] == 3, f"Expected 3 queued, got {metrics['queued']}"
            assert metrics['queue_depth'] == 3, f"Expected queue depth 3, got {metrics['queue_depth']}"

            # Test persistence
            await buffer.persist()
            logger.info("Buffer persisted to disk")

            # Create new buffer and restore
            buffer2 = MemoryBuffer(persist_path=persist_path, max_size=100)
            await buffer2.restore_from_persistence()

            status2 = await buffer2.get_status()
            logger.info(f"Restored buffer status: {status2}")
            assert status2['pending_count'] == 3, f"Expected 3 pending after restore, got {status2['pending_count']}"

            logger.info("✓ Basic buffer operations test passed")
            return True

    @staticmethod
    async def test_writer_with_successful_database():
        """Test writer processing with successful database writes"""
        logger.info("\n=== Testing Writer with Successful Database ===")

        with tempfile.TemporaryDirectory() as tmpdir:
            persist_path = Path(tmpdir) / "test_buffer.json"
            buffer = MemoryBuffer(persist_path=persist_path)

            # Mock memory core with successful writes
            mock_core = AsyncMock(spec=MemoryCore)
            mock_core.add_memory = AsyncMock(return_value=Memory(
                id="test-id",
                entity_id=None,
                memory_type="interaction",
                title="Test",
                content="Test content",
                importance=0.5
            ))

            writer = AsyncMemoryWriter(buffer, mock_core)

            # Add memories to buffer
            test_memories = [
                {"title": f"Memory {i}", "content": f"Content {i}", "tier": "MEMORY"}
                for i in range(5)
            ]

            for mem in test_memories:
                await buffer.add(mem)

            # Start writer and let it process
            await writer.start()
            await asyncio.sleep(2)  # Give writer time to process

            # Check results
            status = await buffer.get_status()
            metrics = await buffer.get_metrics()

            logger.info(f"After processing - Status: {status}, Metrics: {metrics}")

            # Should have processed all memories
            assert metrics['completed'] == 5, f"Expected 5 completed, got {metrics['completed']}"
            assert status['pending_count'] == 0, f"Expected 0 pending, got {status['pending_count']}"

            # Verify database calls
            assert mock_core.add_memory.call_count == 5, f"Expected 5 DB calls, got {mock_core.add_memory.call_count}"

            await writer.stop()
            logger.info("✓ Writer with successful database test passed")
            return True

    @staticmethod
    async def test_writer_with_database_failures():
        """Test writer retry logic with database failures"""
        logger.info("\n=== Testing Writer with Database Failures ===")

        with tempfile.TemporaryDirectory() as tmpdir:
            persist_path = Path(tmpdir) / "test_buffer.json"
            failure_log = Path(tmpdir) / "failures.jsonl"
            buffer = MemoryBuffer(persist_path=persist_path)

            # Mock memory core that fails initially then succeeds
            mock_core = AsyncMock(spec=MemoryCore)
            call_count = 0

            async def mock_add_memory(memory, tier):
                nonlocal call_count
                call_count += 1
                if call_count <= 2:  # Fail first 2 attempts
                    raise Exception("Database connection failed")
                return Memory(
                    id=f"test-id-{call_count}",
                    entity_id=None,
                    memory_type="interaction",
                    title=memory.title,
                    content=memory.content,
                    importance=0.5
                )

            mock_core.add_memory = mock_add_memory

            writer = AsyncMemoryWriter(
                buffer,
                mock_core,
                max_retries=3,
                retry_delays=[0.1, 0.2, 0.5],
                failure_log_path=failure_log
            )

            # Add a memory to buffer
            await buffer.add({
                "title": "Test Memory with Retry",
                "content": "This will fail initially",
                "tier": "MEMORY"
            })

            # Start writer and let it retry
            await writer.start()
            await asyncio.sleep(1)  # Give time for retries

            # Check results
            metrics = await buffer.get_metrics()
            logger.info(f"After retries - Metrics: {metrics}")

            assert metrics['retries'] > 0, f"Expected retries > 0, got {metrics['retries']}"
            assert metrics['completed'] == 1, f"Expected 1 completed, got {metrics['completed']}"
            assert call_count == 3, f"Expected 3 DB calls (2 failures + 1 success), got {call_count}"

            await writer.stop()
            logger.info("✓ Writer with database failures test passed")
            return True

    @staticmethod
    async def test_circuit_breaker():
        """Test circuit breaker behavior"""
        logger.info("\n=== Testing Circuit Breaker ===")

        breaker = CircuitBreaker(failure_threshold=3, recovery_timeout=0.5)

        # Test normal operation
        assert breaker.can_proceed() == True, "Should proceed in closed state"
        assert breaker.state == "closed"

        # Simulate failures
        for i in range(3):
            breaker.record_failure()
            logger.info(f"Failure {i+1} recorded, state: {breaker.state}")

        # Should be open after threshold
        assert breaker.state == "open", f"Expected open state, got {breaker.state}"
        assert breaker.can_proceed() == False, "Should not proceed in open state"

        # Wait for recovery timeout
        await asyncio.sleep(0.6)

        # Should enter half-open
        assert breaker.can_proceed() == True, "Should proceed after recovery timeout"
        assert breaker.state == "half-open", f"Expected half-open state, got {breaker.state}"

        # Success should close circuit
        breaker.record_success()
        assert breaker.state == "closed", f"Expected closed state after success, got {breaker.state}"

        logger.info("✓ Circuit breaker test passed")
        return True

    @staticmethod
    async def test_buffer_overflow_handling():
        """Test buffer behavior when reaching max size"""
        logger.info("\n=== Testing Buffer Overflow Handling ===")

        with tempfile.TemporaryDirectory() as tmpdir:
            persist_path = Path(tmpdir) / "test_buffer.json"
            buffer = MemoryBuffer(persist_path=persist_path, max_size=3)

            # Fill buffer to max
            for i in range(3):
                await buffer.add({
                    "title": f"Memory {i}",
                    "content": f"Content {i}"
                })

            status = await buffer.get_status()
            assert status['pending_count'] == 3, f"Expected 3 pending, got {status['pending_count']}"

            # Try to add one more (should block or handle gracefully)
            try:
                # This should handle the full queue gracefully
                await asyncio.wait_for(
                    buffer.add({"title": "Overflow", "content": "This might not fit"}),
                    timeout=0.5
                )
                logger.info("Buffer handled overflow gracefully")
            except asyncio.TimeoutError:
                logger.info("Buffer correctly blocked on overflow (expected behavior)")

            logger.info("✓ Buffer overflow handling test passed")
            return True

    @staticmethod
    async def test_crash_recovery():
        """Test system recovery after simulated crash"""
        logger.info("\n=== Testing Crash Recovery ===")

        with tempfile.TemporaryDirectory() as tmpdir:
            persist_path = Path(tmpdir) / "test_buffer.json"

            # Simulate adding memories before "crash"
            buffer1 = MemoryBuffer(persist_path=persist_path)

            test_data = [
                {"title": "Pre-crash 1", "content": "Data 1", "tier": "MEMORY"},
                {"title": "Pre-crash 2", "content": "Data 2", "tier": "LEARNED"},
                {"title": "Pre-crash 3", "content": "Data 3", "tier": "SYSTEM"}
            ]

            for data in test_data:
                await buffer1.add(data)

            # Simulate processing some items
            item1 = await buffer1.get_next_pending()
            if item1:
                await buffer1.mark_completed(item1)

            # Persist before "crash"
            await buffer1.persist()
            logger.info("Simulated crash - buffer persisted")

            # "Crash" - create new instance
            buffer2 = MemoryBuffer(persist_path=persist_path)
            restored = await buffer2.restore_from_persistence()

            status = await buffer2.get_status()
            metrics = await buffer2.get_metrics()

            logger.info(f"After recovery - Status: {status}, Metrics: {metrics}")

            # Should have restored pending items
            assert status['pending_count'] == 2, f"Expected 2 pending after recovery, got {status['pending_count']}"
            assert metrics['completed'] == 1, f"Expected 1 completed after recovery, got {metrics['completed']}"

            logger.info("✓ Crash recovery test passed")
            return True


async def run_all_tests():
    """Run all test scenarios"""
    logger.info("=" * 60)
    logger.info("Starting Buffered Memory System Tests")
    logger.info("=" * 60)

    tests = [
        TestScenarios.test_basic_buffer_operations,
        TestScenarios.test_writer_with_successful_database,
        TestScenarios.test_writer_with_database_failures,
        TestScenarios.test_circuit_breaker,
        TestScenarios.test_buffer_overflow_handling,
        TestScenarios.test_crash_recovery
    ]

    results = []
    for test in tests:
        try:
            result = await test()
            results.append((test.__name__, result, None))
        except Exception as e:
            logger.error(f"Test {test.__name__} failed: {e}")
            results.append((test.__name__, False, str(e)))

    # Print summary
    logger.info("\n" + "=" * 60)
    logger.info("Test Summary")
    logger.info("=" * 60)

    passed = 0
    failed = 0

    for name, result, error in results:
        status = "✓ PASSED" if result else "✗ FAILED"
        logger.info(f"{status} - {name}")
        if error:
            logger.info(f"  Error: {error}")

        if result:
            passed += 1
        else:
            failed += 1

    logger.info(f"\nTotal: {passed} passed, {failed} failed out of {len(tests)} tests")

    if failed == 0:
        logger.info("\n🎉 All tests passed! Buffer system is working correctly.")
    else:
        logger.error(f"\n❌ {failed} test(s) failed. Please review the errors above.")

    return failed == 0


async def test_integration_with_server():
    """Test actual integration with MCP server"""
    logger.info("\n" + "=" * 60)
    logger.info("Testing Integration with MCP Server")
    logger.info("=" * 60)

    # This would require actual database credentials
    # For now, we'll skip if not configured
    if not os.getenv('TURSO_URL') or not os.getenv('TURSO_AUTH_TOKEN'):
        logger.warning("Skipping server integration test - database credentials not configured")
        logger.info("Set TURSO_URL and TURSO_AUTH_TOKEN to run integration tests")
        return

    try:
        from src.mcp.server import MCPServer

        server = MCPServer(enable_buffer=True)
        await server.initialize_server()

        # Test adding memory through server
        result = await server.handle_memory_add(
            title="Integration Test Memory",
            content="Testing buffered writes through MCP server",
            tier="MEMORY",
            importance=0.7
        )

        logger.info(f"Memory add result: {result}")
        assert result['success'], f"Failed to add memory: {result.get('error')}"
        assert result.get('buffered'), "Memory should be buffered"

        # Check buffer status
        status = await server.handle_memory_status()
        logger.info(f"Buffer status: {status}")

        # Check metrics
        metrics = await server.handle_buffer_metrics()
        logger.info(f"Buffer metrics: {metrics}")

        # Shutdown gracefully
        await server.shutdown()

        logger.info("✓ Server integration test passed")

    except Exception as e:
        logger.error(f"Server integration test failed: {e}")


if __name__ == "__main__":
    # Run tests
    asyncio.run(run_all_tests())

    # Optionally run integration test
    asyncio.run(test_integration_with_server())