"""
Bug Condition Exploration Test for Terraform Competing Patterns

**Validates: Requirements 1.1, 1.3, 1.4, 1.5, 1.6**

This test MUST FAIL on unfixed code - failure confirms the bug exists.
DO NOT attempt to fix the test or the code when it fails.

This test encodes the expected behavior - it will validate the fix when it passes after implementation.

GOAL: Surface counterexamples that demonstrate:
1. Duplicate Terraform executions when both background and streaming patterns are used
2. Multiple independent ThreadPoolExecutor instances with no coordination
3. Unlimited thread creation under concurrent load

Expected Outcome on UNFIXED code:
- Test FAILS (this is correct - it proves the bug exists)
- Counterexamples show: multiple Terraform processes, multiple thread pools, excessive threads
"""

import pytest
import asyncio
import threading
import sys
import os
from unittest.mock import Mock, patch, MagicMock, AsyncMock
from concurrent.futures import ThreadPoolExecutor
from hypothesis import given, strategies as st, settings, Phase
from uuid import uuid4

# Add backend to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from src.services import deployment_streaming, plan_preview_streaming


class TestCompetingPatternsExploration:
    """
    Bug Condition Exploration Tests
    
    These tests are designed to FAIL on unfixed code to surface counterexamples
    demonstrating the bug condition.
    """
    
    @pytest.mark.asyncio
    async def test_single_global_thread_pool_exists(self):
        """
        **Property 1: Bug Condition - Multiple Independent Thread Pools**
        
        **Validates: Requirements 1.5, 1.6**
        
        Test that the system uses a single global ThreadPoolExecutor across all modules.
        
        On UNFIXED code:
        - deployment_streaming.py has: _executor = ThreadPoolExecutor(max_workers=10)
        - plan_preview_streaming.py has: _executor = ThreadPoolExecutor(max_workers=10)
        - This test will FAIL because there are 2 independent thread pools
        
        On FIXED code:
        - Both modules use terraform_executor.get_global_executor()
        - Only one global ThreadPoolExecutor exists in terraform_executor module
        
        Expected counterexample: "Found 2 ThreadPoolExecutor instances, expected 1"
        """
        from src.services import terraform_executor
        
        # Check if deployment_streaming has its own thread pool (should NOT exist after fix)
        deployment_has_executor = hasattr(deployment_streaming, '_executor')
        deployment_executor = getattr(deployment_streaming, '_executor', None)
        
        # Check if plan_preview_streaming has its own thread pool (should NOT exist after fix)
        preview_has_executor = hasattr(plan_preview_streaming, '_executor')
        preview_executor = getattr(plan_preview_streaming, '_executor', None)
        
        # Get the global executor from terraform_executor
        global_executor = terraform_executor.get_global_executor()
        
        # Count unique ThreadPoolExecutor instances
        executors = []
        
        # Add module-level executors if they exist (bug condition)
        if deployment_has_executor and isinstance(deployment_executor, ThreadPoolExecutor):
            executors.append(deployment_executor)
        if preview_has_executor and isinstance(preview_executor, ThreadPoolExecutor):
            executors.append(preview_executor)
        
        # Add global executor (expected behavior)
        if isinstance(global_executor, ThreadPoolExecutor):
            executors.append(global_executor)
        
        # Check if they are the same instance (shared) or different (independent)
        unique_executors = set(id(e) for e in executors)
        
        # EXPECTED BEHAVIOR: Only 1 global thread pool (from terraform_executor)
        # UNFIXED CODE: Will have 2-3 independent thread pools (one per module + maybe global)
        assert len(unique_executors) == 1, (
            f"Bug detected: Found {len(unique_executors)} independent ThreadPoolExecutor instances. "
            f"Expected 1 shared global thread pool. "
            f"Counterexample: deployment_streaming._executor={id(deployment_executor) if deployment_executor else None}, "
            f"plan_preview_streaming._executor={id(preview_executor) if preview_executor else None}, "
            f"terraform_executor.global={id(global_executor) if global_executor else None}"
        )
        
        # Verify that modules do NOT have their own executors (after fix)
        assert not deployment_has_executor or deployment_executor is None, (
            "deployment_streaming should not have its own _executor after fix"
        )
        assert not preview_has_executor or preview_executor is None, (
            "plan_preview_streaming should not have its own _executor after fix"
        )
    
    @pytest.mark.asyncio
    async def test_no_duplicate_terraform_execution(self):
        """
        **Property 1: Bug Condition - Duplicate Execution**
        
        **Validates: Requirements 1.1, 1.3, 1.4**
        
        Test that the system uses a centralized executor to prevent duplicate executions.
        
        On UNFIXED code:
        - deployment_service.execute_terraform_apply() runs subprocess directly
        - deployment_streaming.stream_terraform_deployment() runs subprocess directly
        - Both execute independently with no coordination
        
        On FIXED code:
        - deployment_service uses terraform_executor.execute_terraform_apply()
        - deployment_streaming monitors output from terraform_executor
        - Only one execution mechanism exists
        
        Expected counterexample: "2 Terraform executions detected for deployment X, expected 1"
        """
        import inspect
        from src.services import deployment_service, terraform_executor
        
        # Check that deployment_service uses terraform_executor
        deploy_source = inspect.getsource(deployment_service.execute_terraform_apply)
        
        # Verify deployment_service delegates to terraform_executor
        uses_centralized_init = 'terraform_executor.execute_terraform_init' in deploy_source
        uses_centralized_plan = 'terraform_executor.execute_terraform_plan' in deploy_source
        uses_centralized_apply = 'terraform_executor.execute_terraform_apply' in deploy_source
        
        assert uses_centralized_init, (
            "deployment_service.execute_terraform_apply should use terraform_executor.execute_terraform_init"
        )
        assert uses_centralized_plan, (
            "deployment_service.execute_terraform_apply should use terraform_executor.execute_terraform_plan"
        )
        assert uses_centralized_apply, (
            "deployment_service.execute_terraform_apply should use terraform_executor.execute_terraform_apply"
        )
        
        # Check that deployment_streaming monitors rather than executes
        stream_source = inspect.getsource(deployment_streaming.stream_terraform_deployment)
        
        # Verify streaming monitors output queue
        monitors_output_queue = 'get_output_queue' in stream_source
        
        assert monitors_output_queue, (
            "deployment_streaming.stream_terraform_deployment should monitor output queue, not execute terraform"
        )
        
        # Verify terraform_executor is the single source of truth for execution
        executor_source = inspect.getsource(terraform_executor.execute_terraform_apply)
        has_subprocess_popen = 'subprocess.Popen' in executor_source
        
        assert has_subprocess_popen, (
            "terraform_executor.execute_terraform_apply should be the only place that runs subprocess.Popen for terraform"
        )
    
    @pytest.mark.asyncio
    @settings(phases=[Phase.generate, Phase.target], max_examples=3)
    @given(
        concurrent_requests=st.integers(min_value=15, max_value=25)
    )
    async def test_thread_pool_capacity_limit_enforced(self, concurrent_requests):
        """
        **Property 1: Bug Condition - Unlimited Thread Creation**
        
        **Validates: Requirements 1.5, 1.6**
        
        Test that concurrent streaming requests respect a global thread pool capacity limit.
        
        On UNFIXED code:
        - Each module has ThreadPoolExecutor(max_workers=10)
        - 15 plan preview requests + 10 deployment requests = 25 concurrent operations
        - With 2 independent pools, this could create 20+ threads with no global limit
        - This test will FAIL because there's no global coordination
        
        Expected counterexample: "50 threads created for 25 requests, exceeds reasonable limit of 10"
        """
        # Check the max_workers setting for each executor
        deployment_executor = getattr(deployment_streaming, '_executor', None)
        preview_executor = getattr(plan_preview_streaming, '_executor', None)
        
        deployment_max_workers = 0
        preview_max_workers = 0
        
        if deployment_executor and isinstance(deployment_executor, ThreadPoolExecutor):
            # Access the private _max_workers attribute
            deployment_max_workers = deployment_executor._max_workers
        
        if preview_executor and isinstance(preview_executor, ThreadPoolExecutor):
            preview_max_workers = preview_executor._max_workers
        
        # Calculate total possible concurrent threads
        total_max_workers = deployment_max_workers + preview_max_workers
        
        # EXPECTED BEHAVIOR: Single global pool with reasonable limit (e.g., 5-10 workers)
        # UNFIXED CODE: Multiple pools with 10 workers each = 20+ total workers
        
        # Check if executors are the same instance (shared)
        is_shared = (deployment_executor is preview_executor) if (deployment_executor and preview_executor) else False
        
        if is_shared:
            # Shared executor - total is just one pool's max_workers
            effective_max_workers = deployment_max_workers
        else:
            # Independent executors - total is sum of both
            effective_max_workers = total_max_workers
        
        # Reasonable limit for a single global pool
        REASONABLE_LIMIT = 10
        
        assert effective_max_workers <= REASONABLE_LIMIT, (
            f"Bug detected: Total thread pool capacity is {effective_max_workers} workers. "
            f"Expected: Single global pool with ≤{REASONABLE_LIMIT} workers. "
            f"Counterexample: deployment_streaming has {deployment_max_workers} workers, "
            f"plan_preview_streaming has {preview_max_workers} workers, "
            f"shared={is_shared}. "
            f"With {concurrent_requests} concurrent requests, this could create excessive threads."
        )
    
    @pytest.mark.asyncio
    async def test_streaming_endpoint_executes_terraform_directly(self):
        """
        **Property 1: Bug Condition - Independent Execution in Streaming**
        
        **Validates: Requirements 1.3, 1.4**
        
        Test that streaming endpoints currently execute Terraform directly rather than
        monitoring background task execution.
        
        On UNFIXED code:
        - stream_terraform_deployment() contains subprocess.Popen(['terraform', ...])
        - This test will FAIL because streaming executes independently
        
        Expected counterexample: "Streaming endpoint executes Terraform directly via subprocess.Popen"
        """
        import inspect
        
        # Check if stream_terraform_deployment function contains subprocess.Popen calls
        source = inspect.getsource(deployment_streaming.stream_terraform_deployment)
        
        has_popen = 'subprocess.Popen' in source
        has_terraform_command = 'terraform' in source and ('apply' in source or 'destroy' in source)
        
        # EXPECTED BEHAVIOR: Streaming should monitor background task, not execute directly
        # UNFIXED CODE: Streaming contains subprocess.Popen with terraform commands
        
        assert not (has_popen and has_terraform_command), (
            f"Bug detected: stream_terraform_deployment() executes Terraform directly. "
            f"Expected: streaming should monitor background task execution. "
            f"Counterexample: Function contains subprocess.Popen={has_popen} and "
            f"terraform commands={has_terraform_command}"
        )
    
    @pytest.mark.asyncio
    async def test_plan_preview_executes_terraform_directly(self):
        """
        **Property 1: Bug Condition - Independent Execution in Plan Preview**
        
        **Validates: Requirements 1.3, 1.4**
        
        Test that plan preview streaming currently executes Terraform directly rather than
        using a centralized executor.
        
        On UNFIXED code:
        - stream_terraform_plan() contains subprocess.Popen(['terraform', 'plan', ...])
        - This test will FAIL because plan preview executes independently
        
        Expected counterexample: "Plan preview executes Terraform directly via subprocess.Popen"
        """
        import inspect
        
        # Check if stream_terraform_plan function contains subprocess.Popen calls
        source = inspect.getsource(plan_preview_streaming.stream_terraform_plan)
        
        has_popen = 'subprocess.Popen' in source
        has_terraform_plan = 'terraform' in source and 'plan' in source
        
        # EXPECTED BEHAVIOR: Plan preview should use centralized executor
        # UNFIXED CODE: Plan preview contains subprocess.Popen with terraform plan commands
        
        assert not (has_popen and has_terraform_plan), (
            f"Bug detected: stream_terraform_plan() executes Terraform directly. "
            f"Expected: plan preview should use centralized executor. "
            f"Counterexample: Function contains subprocess.Popen={has_popen} and "
            f"terraform plan commands={has_terraform_plan}"
        )


if __name__ == '__main__':
    pytest.main([__file__, '-v', '-s'])
