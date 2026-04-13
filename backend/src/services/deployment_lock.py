"""
Deployment Lock Manager

Provides centralized locking mechanism to prevent concurrent Terraform operations
on the same deployment. Uses asyncio.Lock for async-safe coordination.

This service implements a singleton pattern to ensure one lock manager instance
across the application, managing locks for all deployments.
"""

import asyncio
import logging
from typing import Dict
from uuid import UUID

logger = logging.getLogger(__name__)


class DeploymentLockManager:
    """
    Singleton lock manager for deployment operations.
    
    Manages asyncio.Lock instances per deployment_id to prevent concurrent
    Terraform operations (apply, destroy, streaming) on the same deployment.
    
    Thread-safe for async operations using asyncio.Lock.
    """
    
    _instance = None
    
    def __init__(self):
        """Private constructor. Use get_instance() instead."""
        self._locks: Dict[UUID, asyncio.Lock] = {}
        logger.info("DeploymentLockManager initialized")
    
    @classmethod
    def get_instance(cls) -> 'DeploymentLockManager':
        """
        Get singleton instance of DeploymentLockManager.
        
        Returns:
            DeploymentLockManager: Singleton instance
        """
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance
    
    async def acquire_lock(self, deployment_id: UUID, timeout: float = 0) -> bool:
        """
        Try to acquire lock for deployment.
        
        Non-blocking by default (timeout=0). If lock is already held by another
        operation, returns False immediately. Lazy initialization of locks on
        first access.
        
        Args:
            deployment_id: UUID of the deployment
            timeout: Seconds to wait for lock (0 = non-blocking, returns immediately)
        
        Returns:
            True if lock acquired successfully, False if already locked
        
        Examples:
            >>> manager = DeploymentLockManager.get_instance()
            >>> acquired = await manager.acquire_lock(deployment_id)
            >>> if acquired:
            ...     # Execute operation
            ...     await manager.release_lock(deployment_id)
        """
        # Lazy initialization of lock for this deployment
        if deployment_id not in self._locks:
            self._locks[deployment_id] = asyncio.Lock()
            logger.debug(f"Created new lock for deployment {deployment_id}")
        
        lock = self._locks[deployment_id]
        
        if timeout == 0:
            # Non-blocking: return immediately if locked
            if lock.locked():
                logger.warning(
                    f"Lock acquisition failed: deployment {deployment_id} already locked"
                )
                return False
            
            await lock.acquire()
            logger.info(f"Lock acquired for deployment {deployment_id}")
            return True
        else:
            # Blocking with timeout
            try:
                await asyncio.wait_for(lock.acquire(), timeout=timeout)
                logger.info(
                    f"Lock acquired for deployment {deployment_id} after waiting"
                )
                return True
            except asyncio.TimeoutError:
                logger.warning(
                    f"Lock acquisition timeout: deployment {deployment_id} "
                    f"still locked after {timeout}s"
                )
                return False
    
    async def release_lock(self, deployment_id: UUID) -> None:
        """
        Release lock for deployment and clean up to prevent memory leaks.
        
        If the lock exists and is held, releases it and removes the lock object
        from the internal dictionary to prevent memory accumulation over time.
        
        Args:
            deployment_id: UUID of the deployment
        
        Examples:
            >>> manager = DeploymentLockManager.get_instance()
            >>> await manager.release_lock(deployment_id)
        """
        if deployment_id in self._locks:
            lock = self._locks[deployment_id]
            
            if lock.locked():
                lock.release()
                logger.info(f"Lock released for deployment {deployment_id}")
            
            # Clean up lock object to prevent memory leak
            del self._locks[deployment_id]
            logger.debug(f"Lock object cleaned up for deployment {deployment_id}")
        else:
            logger.warning(
                f"Attempted to release non-existent lock for deployment {deployment_id}"
            )
    
    def is_locked(self, deployment_id: UUID) -> bool:
        """
        Check if deployment currently has a lock.
        
        Returns True if a lock exists for this deployment and is currently held,
        False otherwise (no lock exists or lock is not held).
        
        Args:
            deployment_id: UUID of the deployment
        
        Returns:
            True if deployment has an active lock, False otherwise
        
        Examples:
            >>> manager = DeploymentLockManager.get_instance()
            >>> if manager.is_locked(deployment_id):
            ...     raise HTTPException(status_code=409, detail="Operation in progress")
        """
        if deployment_id not in self._locks:
            return False
        
        is_locked = self._locks[deployment_id].locked()
        logger.debug(f"Lock status for deployment {deployment_id}: {is_locked}")
        return is_locked
