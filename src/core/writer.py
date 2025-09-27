#!/usr/bin/env python3
"""
Async Memory Writer
Background worker for processing buffered memory writes with retry logic
"""

import asyncio
import json
import logging
import time
from typing import Optional, Dict, Any
from pathlib import Path
from datetime import datetime
import aiofiles

from .buffer import MemoryBuffer, BufferItem, BufferItemStatus
from .memory_core import MemoryCore
from models.models import Memory, MCPToolResult

logger = logging.getLogger(__name__)


class CircuitBreaker:
    """Circuit breaker to prevent cascading failures"""

    def __init__(self, failure_threshold: int = 5, recovery_timeout: float = 60):
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.failure_count = 0
        self.last_failure_time = 0
        self.state = "closed"  # closed, open, half-open

    def record_success(self):
        """Record successful operation"""
        if self.state == "half-open":
            logger.info("Circuit breaker closing after successful operation")
            self.state = "closed"
            self.failure_count = 0

    def record_failure(self):
        """Record failed operation"""
        self.failure_count += 1
        self.last_failure_time = time.time()

        if self.failure_count >= self.failure_threshold:
            if self.state != "open":
                logger.error(f"Circuit breaker opening after {self.failure_count} failures")
                self.state = "open"

    def can_proceed(self) -> bool:
        """Check if operation can proceed"""
        if self.state == "closed":
            return True

        if self.state == "open":
            # Check if recovery timeout has passed
            if time.time() - self.last_failure_time > self.recovery_timeout:
                logger.info("Circuit breaker entering half-open state")
                self.state = "half-open"
                return True
            return False

        # half-open state
        return True


class AsyncMemoryWriter:
    """
    Background worker for processing memory buffer
    Handles retries, verification, and error recovery
    """

    def __init__(self, buffer: MemoryBuffer, memory_core: MemoryCore,
                 max_retries: int = 3,
                 retry_delays: list = None,
                 failure_log_path: Optional[Path] = None):
        """
        Initialize async writer

        Args:
            buffer: Memory buffer to process
            memory_core: Core memory service for database operations
            max_retries: Maximum retry attempts
            retry_delays: Delays between retries (seconds)
            failure_log_path: Path to log permanent failures
        """
        self.buffer = buffer
        self.memory_core = memory_core
        self.max_retries = max_retries
        self.retry_delays = retry_delays or [1, 5, 30]  # Exponential backoff

        self.failure_log_path = failure_log_path or Path.home() / ".mcp" / "failed_memories.jsonl"
        self.failure_log_path.parent.mkdir(parents=True, exist_ok=True)

        self.circuit_breaker = CircuitBreaker()

        self.running = False
        self.pending_task = None
        self.retry_task = None

        # Statistics
        self.stats = {
            'writes_attempted': 0,
            'writes_succeeded': 0,
            'writes_failed': 0,
            'writes_retried': 0,
            'last_success_time': 0,
            'last_failure_time': 0
        }

    async def start(self):
        """Start background processing"""
        if self.running:
            logger.warning("Writer already running")
            return

        self.running = True

        # Start processing tasks
        self.pending_task = asyncio.create_task(self._process_pending_loop())
        self.retry_task = asyncio.create_task(self._process_retry_loop())

        logger.info("Async memory writer started")

    async def stop(self):
        """Stop background processing"""
        self.running = False

        # Cancel tasks
        if self.pending_task:
            self.pending_task.cancel()
            try:
                await self.pending_task
            except asyncio.CancelledError:
                pass

        if self.retry_task:
            self.retry_task.cancel()
            try:
                await self.retry_task
            except asyncio.CancelledError:
                pass

        logger.info("Async memory writer stopped")

    async def _process_pending_loop(self):
        """Main loop for processing pending writes"""
        while self.running:
            try:
                # Get next item from buffer
                item = await self.buffer.get_next_pending()
                if not item:
                    continue

                # Check circuit breaker
                if not self.circuit_breaker.can_proceed():
                    # Circuit is open, retry later
                    await self._schedule_retry(item, delay=30)
                    logger.warning(f"Circuit open, postponing write for {item.id}")
                    continue

                # Attempt to write
                success = await self._write_with_verification(item)

                if success:
                    await self.buffer.mark_completed(item.id)
                    self.circuit_breaker.record_success()
                else:
                    await self._handle_write_failure(item)
                    self.circuit_breaker.record_failure()

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in pending loop: {e}")
                await asyncio.sleep(1)

    async def _process_retry_loop(self):
        """Loop for processing retries"""
        while self.running:
            try:
                # Check for items to retry
                item = await self.buffer.get_next_retry(timeout=1.0)
                if not item:
                    continue

                # Check circuit breaker
                if not self.circuit_breaker.can_proceed():
                    # Put back for later retry
                    await self._schedule_retry(item, delay=60)
                    continue

                # Attempt to write
                success = await self._write_with_verification(item)

                if success:
                    await self.buffer.mark_completed(item.id)
                    self.circuit_breaker.record_success()
                else:
                    await self._handle_write_failure(item)
                    self.circuit_breaker.record_failure()

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in retry loop: {e}")
                await asyncio.sleep(1)

    async def _write_with_verification(self, item: BufferItem) -> bool:
        """
        Write memory and verify it succeeded

        Args:
            item: Buffer item to write

        Returns:
            True if write succeeded and verified
        """
        self.stats['writes_attempted'] += 1

        try:
            # Create Memory object from data
            memory_data = item.memory_data
            memory = Memory(
                entity_id=memory_data.get('entity_id'),
                memory_type=memory_data.get('memory_type', 'interaction'),
                title=memory_data.get('title', ''),
                content=memory_data.get('content', ''),
                importance=memory_data.get('importance', 0.5),
                tags=json.dumps(memory_data.get('tags')) if memory_data.get('tags') else None,
                metadata=json.dumps(memory_data.get('metadata')) if memory_data.get('metadata') else None
            )

            # Write to database
            tier = memory_data.get('tier', 'MEMORY')
            result = await self.memory_core.add_memory(
                title=memory.title,
                content=memory.content,
                memory_type=memory.memory_type,
                entity_id=memory.entity_id,
                importance=memory.importance,
                tags=memory_data.get('tags'),
                metadata=memory_data.get('metadata'),
                tier=tier
            )

            # Check result
            if isinstance(result, MCPToolResult):
                if result.success:
                    # Verify by reading back (optional extra verification)
                    if memory_data.get('verify_write', False):
                        verify_result = await self._verify_memory_exists(result.data.get('id'))
                        if verify_result:
                            self.stats['writes_succeeded'] += 1
                            self.stats['last_success_time'] = time.time()
                            logger.debug(f"Memory {item.id} written and verified")
                            return True
                        else:
                            logger.warning(f"Memory {item.id} write succeeded but verification failed")
                            item.last_error = "Verification failed"
                            return False
                    else:
                        # Trust the success response
                        self.stats['writes_succeeded'] += 1
                        self.stats['last_success_time'] = time.time()
                        logger.debug(f"Memory {item.id} written successfully")
                        return True
                else:
                    # Write failed
                    item.last_error = result.error or "Unknown error"
                    logger.warning(f"Memory {item.id} write failed: {item.last_error}")
                    return False
            else:
                # Unexpected response format
                item.last_error = "Invalid response from memory core"
                logger.error(f"Unexpected response type for {item.id}: {type(result)}")
                return False

        except ConnectionError as e:
            item.last_error = f"Connection error: {str(e)}"
            logger.error(f"Connection error writing {item.id}: {e}")
            return False

        except Exception as e:
            item.last_error = f"Unexpected error: {str(e)}"
            logger.error(f"Unexpected error writing {item.id}: {e}")
            return False

    async def _verify_memory_exists(self, memory_id: str) -> bool:
        """
        Verify a memory was actually written

        Args:
            memory_id: Memory ID to verify

        Returns:
            True if memory exists in database
        """
        try:
            # Search for the specific memory
            result = await self.memory_core.search_memories(
                query=f"id:{memory_id}",
                limit=1
            )

            if isinstance(result, MCPToolResult) and result.success:
                memories = result.data
                return len(memories) > 0

            return False

        except Exception as e:
            logger.error(f"Error verifying memory {memory_id}: {e}")
            return False

    async def _handle_write_failure(self, item: BufferItem) -> None:
        """Handle a failed write attempt"""
        self.stats['writes_failed'] += 1
        self.stats['last_failure_time'] = time.time()

        if item.attempts >= self.max_retries:
            # Permanent failure
            await self._handle_permanent_failure(item)
        else:
            # Schedule retry
            await self._schedule_retry(item)

    async def _schedule_retry(self, item: BufferItem, delay: Optional[float] = None) -> None:
        """Schedule item for retry"""
        if delay is None:
            # Calculate delay based on attempts
            delay_index = min(item.attempts, len(self.retry_delays) - 1)
            delay = self.retry_delays[delay_index]

        await self.buffer.schedule_retry(item, delay)
        self.stats['writes_retried'] += 1

        logger.info(f"Scheduled retry for {item.id} in {delay}s (attempt {item.attempts + 1}/{self.max_retries})")

    async def _handle_permanent_failure(self, item: BufferItem) -> None:
        """Handle permanent write failure"""
        await self.buffer.mark_failed(item.id, item.last_error or "Max retries exceeded")

        # Log to failure file for manual recovery
        try:
            failure_record = {
                'timestamp': datetime.now().isoformat(),
                'memory_id': item.id,
                'memory_data': item.memory_data,
                'attempts': item.attempts,
                'last_error': item.last_error,
                'queued_at': item.timestamp
            }

            async with aiofiles.open(self.failure_log_path, 'a') as f:
                await f.write(json.dumps(failure_record) + '\n')

            logger.error(f"Logged permanent failure for {item.id} to {self.failure_log_path}")

        except Exception as e:
            logger.error(f"Failed to log permanent failure for {item.id}: {e}")

    async def get_stats(self) -> Dict[str, Any]:
        """Get writer statistics"""
        return {
            **self.stats,
            'circuit_breaker_state': self.circuit_breaker.state,
            'circuit_breaker_failures': self.circuit_breaker.failure_count,
            'buffer_metrics': await self.buffer.get_metrics()
        }

    async def recover_failed_memories(self) -> int:
        """Attempt to recover previously failed memories from log"""
        if not self.failure_log_path.exists():
            return 0

        recovered = 0
        try:
            async with aiofiles.open(self.failure_log_path, 'r') as f:
                lines = await f.readlines()

            # Process each failed memory
            for line in lines:
                try:
                    failure = json.loads(line.strip())
                    memory_data = failure['memory_data']

                    # Re-queue for processing
                    memory_id = await self.buffer.add(memory_data)
                    logger.info(f"Re-queued failed memory {failure['memory_id']} as {memory_id}")
                    recovered += 1

                except Exception as e:
                    logger.error(f"Failed to recover memory: {e}")

            # Clear the failure log after recovery
            if recovered > 0:
                # Archive the old log
                archive_path = self.failure_log_path.with_suffix(f'.{int(time.time())}.jsonl')
                self.failure_log_path.rename(archive_path)
                logger.info(f"Archived failure log to {archive_path}")

        except Exception as e:
            logger.error(f"Error recovering failed memories: {e}")

        return recovered