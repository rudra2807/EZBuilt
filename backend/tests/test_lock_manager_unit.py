"""
Unit tests for DeploymentLockManager

Tests the core locking functionality in isolation.
"""

import asyncio
import uuid
import pytest

from src.services.deployment_lock import DeploymentLockManager


@pytest.mark.asyncio
async def test_lock_manager_singleton():
    """Test that get_instance returns the same instance"""
    manager1 = DeploymentLockManager.get_instance()
    manager2 = DeploymentLockManager.get_instance()
    
    assert manager1 is manager2, "get_instance should return the same instance"


@pytest.mark.asyncio
async def test_acquire_lock_success():
    """Test that acquiring a lock for the first time succeeds"""
    manager = DeploymentLockManager.get_instance()
    deployment_id = uuid.uuid4()
    
    acquired = await manager.acquire_lock(deployment_id, timeout=0)
    
    assert acquired is True, "First lock acquisition should succeed"
    
    # Cleanup
    await manager.release_lock(deployment_id)


@pytest.mark.asyncio
async def test_acquire_lock_twice_fails():
    """Test that acquiring the same lock twice fails"""
    manager = DeploymentLockManager.get_instance()
    deployment_id = uuid.uuid4()
    
    # First acquisition succeeds
    acquired1 = await manager.acquire_lock(deployment_id, timeout=0)
    assert acquired1 is True, "First lock acquisition should succeed"
    
    # Second acquisition fails
    acquired2 = await manager.acquire_lock(deployment_id, timeout=0)
    assert acquired2 is False, "Second lock acquisition should fail"
    
    # Cleanup
    await manager.release_lock(deployment_id)


@pytest.mark.asyncio
async def test_is_locked():
    """Test that is_locked returns correct status"""
    manager = DeploymentLockManager.get_instance()
    deployment_id = uuid.uuid4()
    
    # Initially not locked
    assert manager.is_locked(deployment_id) is False, "Should not be locked initially"
    
    # Acquire lock
    await manager.acquire_lock(deployment_id, timeout=0)
    
    # Now locked
    assert manager.is_locked(deployment_id) is True, "Should be locked after acquisition"
    
    # Release lock
    await manager.release_lock(deployment_id)
    
    # Not locked anymore
    assert manager.is_locked(deployment_id) is False, "Should not be locked after release"


@pytest.mark.asyncio
async def test_release_lock():
    """Test that releasing a lock allows re-acquisition"""
    manager = DeploymentLockManager.get_instance()
    deployment_id = uuid.uuid4()
    
    # Acquire lock
    acquired1 = await manager.acquire_lock(deployment_id, timeout=0)
    assert acquired1 is True
    
    # Release lock
    await manager.release_lock(deployment_id)
    
    # Can acquire again
    acquired2 = await manager.acquire_lock(deployment_id, timeout=0)
    assert acquired2 is True, "Should be able to acquire lock after release"
    
    # Cleanup
    await manager.release_lock(deployment_id)


@pytest.mark.asyncio
async def test_different_deployments_independent():
    """Test that locks for different deployments are independent"""
    manager = DeploymentLockManager.get_instance()
    deployment_id1 = uuid.uuid4()
    deployment_id2 = uuid.uuid4()
    
    # Acquire lock for deployment 1
    acquired1 = await manager.acquire_lock(deployment_id1, timeout=0)
    assert acquired1 is True
    
    # Can still acquire lock for deployment 2
    acquired2 = await manager.acquire_lock(deployment_id2, timeout=0)
    assert acquired2 is True, "Different deployments should have independent locks"
    
    # Cleanup
    await manager.release_lock(deployment_id1)
    await manager.release_lock(deployment_id2)


@pytest.mark.asyncio
async def test_lock_cleanup_prevents_memory_leak():
    """Test that releasing a lock cleans up the lock object"""
    manager = DeploymentLockManager.get_instance()
    deployment_id = uuid.uuid4()
    
    # Acquire and release lock
    await manager.acquire_lock(deployment_id, timeout=0)
    await manager.release_lock(deployment_id)
    
    # Lock object should be cleaned up
    assert deployment_id not in manager._locks, "Lock object should be removed after release"


@pytest.mark.asyncio
async def test_concurrent_acquire_attempts():
    """Test that concurrent attempts to acquire the same lock behave correctly"""
    manager = DeploymentLockManager.get_instance()
    deployment_id = uuid.uuid4()
    
    results = []
    
    async def try_acquire():
        acquired = await manager.acquire_lock(deployment_id, timeout=0)
        results.append(acquired)
        if acquired:
            await asyncio.sleep(0.1)  # Hold lock briefly
            await manager.release_lock(deployment_id)
    
    # Start multiple concurrent acquisition attempts
    await asyncio.gather(
        try_acquire(),
        try_acquire(),
        try_acquire(),
    )
    
    # Exactly one should succeed
    assert sum(results) == 1, f"Exactly one acquisition should succeed, got {sum(results)}"
