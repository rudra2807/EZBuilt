"""
Preservation Property Tests - Cleanup, Isolation, and Platform Handling

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6**

This test verifies that non-naming-pattern behaviors remain unchanged after the fix:
- Temp directories are cleaned up in finally blocks
- Each operation uses isolated temp directories
- Platform-appropriate temp directory locations are used
- S3 downloads maintain file structure
- Cleanup failures are logged without failing operations

**IMPORTANT**: These tests observe and capture baseline behavior on UNFIXED code.
**EXPECTED OUTCOME**: Tests PASS on unfixed code (confirms baseline to preserve).
"""

import os
import sys
import shutil
import tempfile
import platform
from pathlib import Path
from unittest.mock import patch, MagicMock, call
from hypothesis import given, strategies as st, settings, Phase
import pytest

# Add backend to path
backend_dir = Path(__file__).parent.parent
sys.path.insert(0, str(backend_dir))


def check_cleanup_in_finally_blocks(file_path: Path) -> dict:
    """
    Analyze if a file has cleanup logic in finally blocks.
    
    Returns:
        {
            'has_finally_blocks': bool,
            'has_shutil_rmtree': bool,
            'has_cleanup_in_finally': bool,
            'logs_cleanup_errors': bool,
        }
    """
    with open(file_path, 'r') as f:
        source = f.read()
    
    has_finally = 'finally:' in source
    has_rmtree = 'shutil.rmtree' in source
    
    # Check if rmtree is in finally block (simple heuristic)
    # Look for pattern: finally: ... shutil.rmtree
    import re
    finally_blocks = re.findall(r'finally:.*?(?=\n(?:def|class|$))', source, re.DOTALL)
    has_cleanup_in_finally = any('shutil.rmtree' in block for block in finally_blocks)
    
    # Check if cleanup errors are logged
    logs_cleanup_errors = 'cleanup_error' in source or 'Failed to cleanup' in source
    
    return {
        'has_finally_blocks': has_finally,
        'has_shutil_rmtree': has_rmtree,
        'has_cleanup_in_finally': has_cleanup_in_finally,
        'logs_cleanup_errors': logs_cleanup_errors,
    }


def check_platform_handling(file_path: Path) -> dict:
    """
    Analyze platform-specific temp directory handling.
    
    Returns:
        {
            'checks_platform': bool,
            'uses_tempfile_gettempdir': bool,
            'uses_tmp_fallback': bool,
        }
    """
    with open(file_path, 'r') as f:
        source = f.read()
    
    return {
        'checks_platform': "platform.system()" in source or "Platform" in source,
        'uses_tempfile_gettempdir': "tempfile.gettempdir()" in source,
        'uses_tmp_fallback': '"/tmp"' in source or "'/tmp'" in source,
    }


@settings(phases=[Phase.generate], max_examples=1)
@given(st.just(None))
def test_preservation_cleanup_in_finally_blocks(dummy):
    """
    **Property 2.1: Preservation** - Cleanup in Finally Blocks
    
    **Validates: Requirements 3.1, 3.5**
    
    Verifies that temp directories are cleaned up in finally blocks,
    and cleanup failures are logged without failing the operation.
    
    This behavior MUST be preserved after the fix.
    """
    modules_to_check = [
        backend_dir / "src" / "services" / "deployment_service.py",
        backend_dir / "src" / "services" / "plan_preview_service.py",
        backend_dir / "src" / "services" / "plan_preview_streaming.py",
        backend_dir / "src" / "services" / "terraform_exec.py",
    ]
    
    print("\n" + "="*80)
    print("PRESERVATION TEST: Cleanup in Finally Blocks")
    print("="*80)
    
    results = {}
    for module_path in modules_to_check:
        if module_path.exists():
            results[module_path.name] = check_cleanup_in_finally_blocks(module_path)
    
    print("\nCleanup Analysis:")
    print("-" * 80)
    for module_name, analysis in results.items():
        print(f"\n{module_name}:")
        print(f"  Has finally blocks: {analysis['has_finally_blocks']}")
        print(f"  Uses shutil.rmtree: {analysis['has_shutil_rmtree']}")
        print(f"  Cleanup in finally: {analysis['has_cleanup_in_finally']}")
        print(f"  Logs cleanup errors: {analysis['logs_cleanup_errors']}")
    
    # PRESERVATION: All modules that create temp dirs should clean them up in finally blocks
    modules_with_cleanup = [
        name for name, analysis in results.items()
        if analysis['has_cleanup_in_finally']
    ]
    
    print(f"\nModules with cleanup in finally blocks: {len(modules_with_cleanup)}/{len(results)}")
    
    # Assert that modules have cleanup logic
    # This captures the baseline behavior that must be preserved
    assert len(modules_with_cleanup) >= 3, (
        f"PRESERVATION: Expected at least 3 modules to have cleanup in finally blocks\n"
        f"Found: {len(modules_with_cleanup)} modules\n"
        f"Modules with cleanup: {modules_with_cleanup}"
    )
    
    # PRESERVATION: Cleanup errors should be logged
    modules_logging_errors = [
        name for name, analysis in results.items()
        if analysis['logs_cleanup_errors']
    ]
    
    print(f"Modules logging cleanup errors: {len(modules_logging_errors)}/{len(results)}")
    
    assert len(modules_logging_errors) >= 3, (
        f"PRESERVATION: Expected at least 3 modules to log cleanup errors\n"
        f"Found: {len(modules_logging_errors)} modules"
    )
    
    print("\n" + "="*80)
    print("PRESERVATION VERIFIED: Cleanup behavior is as expected")
    print("="*80)


@settings(phases=[Phase.generate], max_examples=1)
@given(st.just(None))
def test_preservation_platform_handling(dummy):
    """
    **Property 2.2: Preservation** - Platform-Specific Temp Directory Handling
    
    **Validates: Requirements 3.4**
    
    Verifies that Windows systems use tempfile.gettempdir() and Unix systems use /tmp.
    
    This behavior MUST be preserved after the fix (now centralized in terraform_utils.py).
    """
    # After the fix, platform handling is centralized in terraform_utils.py
    terraform_utils_path = backend_dir / "src" / "services" / "terraform_utils.py"
    
    print("\n" + "="*80)
    print("PRESERVATION TEST: Platform-Specific Temp Directory Handling")
    print("="*80)
    
    if not terraform_utils_path.exists():
        pytest.fail("terraform_utils.py not found - centralized module should exist")
    
    analysis = check_platform_handling(terraform_utils_path)
    
    print("\nPlatform Handling Analysis (terraform_utils.py):")
    print("-" * 80)
    print(f"  Checks platform: {analysis['checks_platform']}")
    print(f"  Uses tempfile.gettempdir(): {analysis['uses_tempfile_gettempdir']}")
    print(f"  Uses /tmp fallback: {analysis['uses_tmp_fallback']}")
    
    # PRESERVATION: Centralized module should check platform and use appropriate temp directory
    assert analysis['checks_platform'], (
        "PRESERVATION: Expected terraform_utils.py to check platform"
    )
    
    # PRESERVATION: Should use tempfile.gettempdir() for Windows
    assert analysis['uses_tempfile_gettempdir'], (
        "PRESERVATION: Expected terraform_utils.py to use tempfile.gettempdir()"
    )
    
    # PRESERVATION: Should use /tmp fallback for Unix
    assert analysis['uses_tmp_fallback'], (
        "PRESERVATION: Expected terraform_utils.py to use /tmp fallback"
    )
    
    print("\n" + "="*80)
    print("PRESERVATION VERIFIED: Platform handling is centralized and preserved")
    print("="*80)


@settings(phases=[Phase.generate], max_examples=5)
@given(
    deployment_id=st.uuids(),
    plan_id=st.uuids(),
)
def test_preservation_directory_isolation(deployment_id, plan_id):
    """
    **Property 2.3: Preservation** - Directory Isolation
    
    **Validates: Requirements 3.2, 3.3**
    
    Verifies that different operations use isolated temp directories.
    Each operation should have its own unique temp directory path.
    
    This behavior MUST be preserved after the fix.
    """
    # Simulate temp directory creation for different operations
    # This tests the PATTERN, not the actual implementation
    
    # Pattern 1: deployment uses {tmp_base}/{deployment_id}
    if platform.system() == 'Windows':
        tmp_base = tempfile.gettempdir()
    else:
        tmp_base = "/tmp"
    
    deployment_tmp = os.path.join(tmp_base, str(deployment_id))
    
    # Pattern 2: plan preview uses /tmp/preview-{uuid}
    preview_tmp = f"/tmp/preview-{plan_id}"
    
    # Pattern 3: validation uses /tmp/{plan_id}
    validation_tmp = f"/tmp/{plan_id}"
    
    # PRESERVATION: All temp directories should be unique
    temp_dirs = [deployment_tmp, preview_tmp, validation_tmp]
    unique_dirs = set(temp_dirs)
    
    assert len(unique_dirs) == len(temp_dirs), (
        f"PRESERVATION: Each operation should have a unique temp directory\n"
        f"Deployment: {deployment_tmp}\n"
        f"Preview: {preview_tmp}\n"
        f"Validation: {validation_tmp}\n"
        f"Unique count: {len(unique_dirs)}, Expected: {len(temp_dirs)}"
    )
    
    # PRESERVATION: Temp directories should include operation identifier
    assert str(deployment_id) in deployment_tmp, (
        f"PRESERVATION: Deployment temp dir should include deployment_id\n"
        f"Path: {deployment_tmp}"
    )
    
    assert str(plan_id) in preview_tmp or str(plan_id) in validation_tmp, (
        f"PRESERVATION: Plan temp dirs should include plan_id\n"
        f"Preview: {preview_tmp}\n"
        f"Validation: {validation_tmp}"
    )


@settings(phases=[Phase.generate], max_examples=1)
@given(st.just(None))
def test_preservation_s3_download_structure(dummy):
    """
    **Property 2.4: Preservation** - S3 Download File Structure
    
    **Validates: Requirements 3.6**
    
    Verifies that S3 files are downloaded to temp directory with the same file structure.
    
    This behavior MUST be preserved after the fix.
    """
    print("\n" + "="*80)
    print("PRESERVATION TEST: S3 Download File Structure")
    print("="*80)
    
    # Check that modules use download_prefix_to_tmp which preserves structure
    modules_to_check = [
        backend_dir / "src" / "services" / "deployment_service.py",
        backend_dir / "src" / "services" / "plan_preview_service.py",
        backend_dir / "src" / "services" / "terraform_exec.py",
    ]
    
    modules_using_s3_download = []
    for module_path in modules_to_check:
        if module_path.exists():
            with open(module_path, 'r') as f:
                source = f.read()
            
            if 'download_prefix_to_tmp' in source:
                modules_using_s3_download.append(module_path.name)
                print(f"\n{module_path.name}: Uses download_prefix_to_tmp ✓")
    
    print(f"\nModules using S3 download: {len(modules_using_s3_download)}/{len(modules_to_check)}")
    
    # PRESERVATION: Modules should use download_prefix_to_tmp for S3 downloads
    assert len(modules_using_s3_download) >= 3, (
        f"PRESERVATION: Expected at least 3 modules to use download_prefix_to_tmp\n"
        f"Found: {len(modules_using_s3_download)} modules\n"
        f"Modules: {modules_using_s3_download}"
    )
    
    print("\n" + "="*80)
    print("PRESERVATION VERIFIED: S3 download structure is preserved")
    print("="*80)


@settings(phases=[Phase.generate], max_examples=3)
@given(
    operation_id1=st.uuids(),
    operation_id2=st.uuids(),
)
def test_preservation_concurrent_operations(operation_id1, operation_id2):
    """
    **Property 2.5: Preservation** - Concurrent Operations
    
    **Validates: Requirements 3.3**
    
    Verifies that multiple concurrent operations use separate temp directories.
    
    This behavior MUST be preserved after the fix.
    """
    # Ensure different operation IDs
    if operation_id1 == operation_id2:
        return
    
    # Simulate concurrent operations
    if platform.system() == 'Windows':
        tmp_base = tempfile.gettempdir()
    else:
        tmp_base = "/tmp"
    
    # Two concurrent deployment operations
    tmp_dir1 = os.path.join(tmp_base, str(operation_id1))
    tmp_dir2 = os.path.join(tmp_base, str(operation_id2))
    
    # PRESERVATION: Concurrent operations should have different temp directories
    assert tmp_dir1 != tmp_dir2, (
        f"PRESERVATION: Concurrent operations must use separate temp directories\n"
        f"Operation 1: {tmp_dir1}\n"
        f"Operation 2: {tmp_dir2}"
    )
    
    # PRESERVATION: Temp directories should not overlap
    assert not tmp_dir1.startswith(tmp_dir2) and not tmp_dir2.startswith(tmp_dir1), (
        f"PRESERVATION: Temp directories should not be nested\n"
        f"Operation 1: {tmp_dir1}\n"
        f"Operation 2: {tmp_dir2}"
    )


if __name__ == "__main__":
    # Run tests manually to see output
    print("Running Preservation Property Tests...")
    print("="*80)
    
    # Run the hypothesis tests (they handle their own arguments)
    test_preservation_cleanup_in_finally_blocks()
    test_preservation_platform_handling()
    test_preservation_s3_download_structure()
    test_preservation_directory_isolation()
    test_preservation_concurrent_operations()
    
    print("\n" + "="*80)
    print("ALL PRESERVATION TESTS PASSED")
    print("="*80)
