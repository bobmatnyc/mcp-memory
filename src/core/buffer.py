#!/usr/bin/env python3
"""
Memory Buffer System
Provides fast, non-blocking memory writes with eventual consistency
"""

import asyncio
import json
import time
import uuid
from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from enum import Enum
import logging
import aiofiles
from collections import deque

logger = logging.getLogger(__name__)


class BufferItemStatus(Enum):
    """Status of buffered items"""
    PENDING = "pending"
    WRITING = "writing"
    RETRYING = "retrying"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class BufferItem:
    """Item in the memory buffer"""
    id: str
    memory_data: Dict[str, Any]
    status: BufferItemStatus
    timestamp: float
    attempts: int = 0
    last_error: Optional[str] = None
    completed_at: Optional[float] = None

    def to_dict(self) -> Dict:
        """Convert to dictionary for persistence"""
        data = asdict(self)
        data['status'] = self.status.value
        return data

    @classmethod
    def from_dict(cls, data: Dict) -> 'BufferItem':
        """Create from dictionary"""
        data['status'] = BufferItemStatus(data['status'])
        return cls(**data)


class MemoryBuffer:
    """
    Local write buffer with persistence
    Provides immediate response and eventual consistency
    """

    def __init__(self, persist_path: Optional[Path] = None, max_size: int = 10000):
        """
        Initialize memory buffer

        Args:
            persist_path: Path to persistence file (default: ~/.mcp/memory_buffer.json)
            max_size: Maximum buffer size before blocking
        """
        self.persist_path = persist_path or Path.home() / ".mcp" / "memory_buffer.json"
        self.persist_path.parent.mkdir(parents=True, exist_ok=True)

        self.max_size = max_size

        # Queues for different stages
        self.pending_queue = asyncio.Queue(maxsize=max_size)
        self.retry_queue = asyncio.PriorityQueue()  # (retry_time, item)

        # Quick lookup cache
        self.items_cache: Dict[str, BufferItem] = {}

        # Metrics
        self.metrics = {
            'queued': 0,
            'completed': 0,
            'failed': 0,
            'retries': 0,
            'queue_depth': 0,
            'last_write_time': 0,
            'total_write_time': 0
        }

        # Completed items ring buffer (last 100)
        self.completed_items = deque(maxlen=100)

        # Failed items for investigation
        self.failed_items = deque(maxlen=50)

        # Lock for persistence operations
        self._persist_lock = asyncio.Lock()
        self._last_persist = 0
        self._persist_interval = 5  # seconds

    async def add(self, memory_data: Dict[str, Any]) -> str:
        """
        Add memory to buffer for async write

        Args:
            memory_data: Memory data to write

        Returns:
            memory_id: Unique ID for tracking
        """
        memory_id = str(uuid.uuid4())

        item = BufferItem(
            id=memory_id,
            memory_data=memory_data,
            status=BufferItemStatus.PENDING,
            timestamp=time.time(),
            attempts=0
        )

        # Add to queue (non-blocking if not full)
        try:
            self.pending_queue.put_nowait(item)
        except asyncio.QueueFull:
            # Queue is full, need to wait
            logger.warning(f"Buffer full ({self.max_size}), waiting...")
            await self.pending_queue.put(item)

        # Add to cache for quick lookup
        self.items_cache[memory_id] = item

        # Update metrics
        self.metrics['queued'] += 1
        self.metrics['queue_depth'] = self.pending_queue.qsize()

        # Persist if needed (async, non-blocking)
        asyncio.create_task(self._persist_if_needed())

        logger.debug(f"Buffered memory {memory_id}, queue depth: {self.pending_queue.qsize()}")

        return memory_id

    async def get_next_pending(self) -> Optional[BufferItem]:
        """Get next item to write (blocking)"""
        try:
            item = await self.pending_queue.get()
            item.status = BufferItemStatus.WRITING
            self.metrics['queue_depth'] = self.pending_queue.qsize()
            return item
        except asyncio.CancelledError:
            return None

    async def get_next_retry(self, timeout: float = 1.0) -> Optional[BufferItem]:
        """Get next item to retry if due"""
        try:
            # Wait for item with timeout
            retry_time, item = await asyncio.wait_for(
                self.retry_queue.get(),
                timeout=timeout
            )

            # Check if it's time to retry
            if retry_time <= time.time():
                item.status = BufferItemStatus.RETRYING
                return item
            else:
                # Not time yet, put it back
                await self.retry_queue.put((retry_time, item))
                return None

        except asyncio.TimeoutError:
            return None
        except asyncio.CancelledError:
            return None

    async def mark_completed(self, item_or_id) -> None:
        """Mark item as successfully written"""
        # Handle both BufferItem and string ID
        if isinstance(item_or_id, BufferItem):
            memory_id = item_or_id.id
        else:
            memory_id = item_or_id

        if memory_id in self.items_cache:
            item = self.items_cache[memory_id]
            item.status = BufferItemStatus.COMPLETED
            item.completed_at = time.time()

            # Move to completed buffer
            self.completed_items.append(item)

            # Update metrics
            self.metrics['completed'] += 1
            write_time = item.completed_at - item.timestamp
            self.metrics['total_write_time'] += write_time
            self.metrics['last_write_time'] = write_time

            logger.info(f"Memory {memory_id} written successfully after {item.attempts} attempts, {write_time:.2f}s")

            # Remove from cache after a delay
            asyncio.create_task(self._cleanup_item(memory_id, delay=60))

    async def mark_failed(self, memory_id: str, error: str) -> None:
        """Mark item as permanently failed"""
        if memory_id in self.items_cache:
            item = self.items_cache[memory_id]
            item.status = BufferItemStatus.FAILED
            item.last_error = error
            item.completed_at = time.time()

            # Move to failed buffer
            self.failed_items.append(item)

            # Update metrics
            self.metrics['failed'] += 1

            logger.error(f"Memory {memory_id} permanently failed after {item.attempts} attempts: {error}")

            # Keep in cache for status queries
            asyncio.create_task(self._cleanup_item(memory_id, delay=300))

    async def schedule_retry(self, item: BufferItem, delay: float) -> None:
        """Schedule item for retry"""
        item.attempts += 1
        item.status = BufferItemStatus.RETRYING
        retry_time = time.time() + delay

        await self.retry_queue.put((retry_time, item))

        self.metrics['retries'] += 1

        logger.debug(f"Scheduled retry for {item.id} in {delay}s (attempt {item.attempts})")

    async def get_status(self) -> Dict[str, Any]:
        """Get overall buffer status"""
        # Count items by status
        pending_count = self.pending_queue.qsize()
        retry_count = self.retry_queue.qsize()

        # Count processing items (in cache but not completed/failed)
        processing_count = 0
        for item in self.items_cache.values():
            if item.status == BufferItemStatus.WRITING:
                processing_count += 1

        return {
            'pending_count': pending_count,
            'retry_count': retry_count,
            'processing_count': processing_count,
            'completed_count': len(self.completed_items),
            'failed_count': len(self.failed_items),
            'total_in_cache': len(self.items_cache)
        }

    async def get_item_status(self, memory_id: str) -> Dict[str, Any]:
        """Get status of a specific buffered memory"""
        if memory_id not in self.items_cache:
            # Check completed items
            for item in self.completed_items:
                if item.id == memory_id:
                    return {
                        'status': item.status.value,
                        'completed_at': item.completed_at,
                        'attempts': item.attempts
                    }

            # Check failed items
            for item in self.failed_items:
                if item.id == memory_id:
                    return {
                        'status': item.status.value,
                        'error': item.last_error,
                        'attempts': item.attempts
                    }

            return {'status': 'unknown'}

        item = self.items_cache[memory_id]
        return {
            'status': item.status.value,
            'attempts': item.attempts,
            'queued_at': item.timestamp,
            'last_error': item.last_error,
            'completed_at': item.completed_at
        }

    async def get_metrics(self) -> Dict[str, Any]:
        """Get buffer metrics"""
        total_writes = max(self.metrics['completed'] + self.metrics['failed'], 1)

        return {
            'queued': self.metrics['queued'],
            'completed': self.metrics['completed'],
            'failed': self.metrics['failed'],
            'retries': self.metrics['retries'],
            'success_rate': self.metrics['completed'] / total_writes,
            'queue_depth': self.metrics['queue_depth'],
            'retry_queue_depth': self.retry_queue.qsize(),
            'avg_write_time': self.metrics['total_write_time'] / max(self.metrics['completed'], 1),
            'last_write_time': self.metrics['last_write_time'],
            'cache_size': len(self.items_cache)
        }

    async def persist(self) -> None:
        """Persist buffer state to disk"""
        async with self._persist_lock:
            try:
                # Collect all items
                state = {
                    'version': '1.0',
                    'timestamp': time.time(),
                    'metrics': self.metrics,
                    'pending': [],
                    'retry': [],
                    'cache': {}
                }

                # Get pending items (non-destructive)
                pending_items = []
                for _ in range(self.pending_queue.qsize()):
                    try:
                        item = self.pending_queue.get_nowait()
                        pending_items.append(item)
                        state['pending'].append(item.to_dict())
                    except asyncio.QueueEmpty:
                        break

                # Put them back
                for item in pending_items:
                    self.pending_queue.put_nowait(item)

                # Get retry items (non-destructive)
                retry_items = []
                for _ in range(self.retry_queue.qsize()):
                    try:
                        retry_time, item = self.retry_queue.get_nowait()
                        retry_items.append((retry_time, item))
                        state['retry'].append({
                            'retry_time': retry_time,
                            'item': item.to_dict()
                        })
                    except asyncio.QueueEmpty:
                        break

                # Put them back
                for retry_time, item in retry_items:
                    self.retry_queue.put_nowait((retry_time, item))

                # Add cache items
                for memory_id, item in self.items_cache.items():
                    state['cache'][memory_id] = item.to_dict()

                # Write to temp file then rename (atomic)
                temp_file = self.persist_path.with_suffix('.tmp')

                async with aiofiles.open(temp_file, 'w') as f:
                    await f.write(json.dumps(state, indent=2, default=str))

                # Atomic rename
                temp_file.replace(self.persist_path)

                self._last_persist = time.time()

                logger.debug(f"Persisted buffer: {len(state['pending'])} pending, {len(state['retry'])} retry")

            except Exception as e:
                logger.error(f"Failed to persist buffer: {e}")

    async def restore_from_persistence(self) -> int:
        """Restore buffer from persistence (alias for restore)"""
        return await self.restore()

    async def restore(self) -> int:
        """Restore buffer from disk"""
        if not self.persist_path.exists():
            logger.debug("No persistence file found")
            return 0

        try:
            async with aiofiles.open(self.persist_path, 'r') as f:
                content = await f.read()
                state = json.loads(content)

            restored_count = 0

            # Restore metrics
            self.metrics.update(state.get('metrics', {}))

            # Restore pending items
            for item_data in state.get('pending', []):
                item = BufferItem.from_dict(item_data)
                await self.pending_queue.put(item)
                self.items_cache[item.id] = item
                restored_count += 1

            # Restore retry items
            for retry_data in state.get('retry', []):
                item = BufferItem.from_dict(retry_data['item'])
                retry_time = retry_data['retry_time']
                await self.retry_queue.put((retry_time, item))
                self.items_cache[item.id] = item
                restored_count += 1

            # Restore cache items not in queues
            for memory_id, item_data in state.get('cache', {}).items():
                if memory_id not in self.items_cache:
                    item = BufferItem.from_dict(item_data)
                    self.items_cache[memory_id] = item

            logger.info(f"Restored {restored_count} items from persistence")
            return restored_count

        except Exception as e:
            logger.error(f"Failed to restore buffer: {e}")
            # Rename corrupted file
            backup_path = self.persist_path.with_suffix('.corrupted')
            self.persist_path.rename(backup_path)
            logger.info(f"Moved corrupted persistence file to {backup_path}")
            return 0

    async def _persist_if_needed(self) -> None:
        """Persist if interval has passed"""
        if time.time() - self._last_persist > self._persist_interval:
            await self.persist()

    async def _cleanup_item(self, memory_id: str, delay: float) -> None:
        """Remove item from cache after delay"""
        await asyncio.sleep(delay)
        if memory_id in self.items_cache:
            del self.items_cache[memory_id]
            logger.debug(f"Cleaned up cache entry for {memory_id}")

    async def close(self) -> None:
        """Close buffer and persist final state"""
        await self.persist()
        logger.info("Buffer closed and persisted")