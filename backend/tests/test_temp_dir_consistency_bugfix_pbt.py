"""
Bug Condition Exploration Test - Inconsistent Temp Directory Naming Patterns

**Validates: Requirements 1.1, 1.2, 1.3, 1.4, 1.5, 1.6**

This test verifies the bug condition: different modules use inconsistent temporary
directory naming patterns for Terraform operations.

**CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists.
**DO NOT attempt to fix the test or the code when it fails.**
**NOTE**: This test encodes the expected behavior - it will validate the fix when it passes.

**GOAL**: Surface counterexamples that demonstrate inconsistent naming patterns across modules.

Current inconsistent patterns observed:
- deployment_service.py: {tmp_base}/{deployment_id}
- plan_preview_service.py: /tmp/preview-{uuid}
- plan_preview_streaming.py: {tmp_base}/preview-{uuid}
- terraform_exec.py: /tmp/{plan_id}

Expected behavior after fix:
- All modules use centralized get_terraform_temp_dir() function
- Consistent patterns: {tmp_base}/terraform-{operation_type}-{operation_id}
"""

import os
import sys
import ast
import re
import tempfile
import platform
from pathlib import Path
from unittest.mock import patch, MagicMock
from hypothesis import given, strategies as st, settings, Phase

# Add backend to path
backend_dir = Path(__file__).parent.parent
sys.path.insert(0, str(backend_dir))


def extract_temp_dir_pattern_from_source(file_path: str, function_name: str) -> str:
    """
    Extract the temp directory creation pattern from source code.
    
    Returns the pattern string or empty string if not found.
    """
    with open(file_path, 'r') as f:
        source = f.read()
    
    # Look for temp directory assignment patterns
    patterns = [
        r'tmp_dir\s*=\s*["\']([^"\']+)["\']',  # tmp_dir = "/tmp/..."
        r'tmp_dir\s*=\s*f["\']([^"\']+)["\']',  # tmp_dir = f"/tmp/..."
        r'tmp_dir\s*=\s*os\.path\.join\([^)]+\)',  # tmp_dir = os.path.join(...)
    ]
    
    for pattern in patterns:
        matches = re.findall(pattern, source)
        if matches:
            return matches[0] if isinstance(matches[0], str) else str(matches[0])
    
    return ""


def check_centralized_function_exists() -> bool:
    """
    Check if a centralized get_terraform_temp_dir() function exists.
    
    Returns True if the function exists in terraform_utils.py, False otherwise.
    """
    terraform_utils_path = backend_dir / "src" / "services" / "terraform_utils.py"
    
    if not terraform_utils_path.exists():
        return False
    
    with open(terraform_utils_path, 'r') as f:
        source = f.read()
    
    # Check if get_terraform_temp_dir function exists
    return 'def get_terraform_temp_dir' in source


def analyze_temp_dir_creation_in_file(file_path: Path) -> dict:
    """
    Analyze how a file creates temp directories.
    
    Returns:
        {
            'uses_centralized_function': bool,
            'inline_patterns': list of pattern strings found,
            'uses_tmp_base': bool,
            'uses_hardcoded_tmp': bool,
        }
    """
    with open(file_path, 'r') as f:
        source = f.read()
    
    result = {
        'uses_centralized_function': 'get_terraform_temp_dir' in source,
        'inline_patterns': [],
        'uses_tmp_base': 'tmp_base' in source,
        'uses_hardcoded_tmp': '"/tmp/' in source or "'/tmp/" in source,
    }
    
    # Extract inline temp directory patterns
    # Pattern 1: tmp_dir = f"/tmp/..."
    pattern1 = re.findall(r'tmp_dir\s*=\s*f["\']([^"\']+)["\']', source)
    result['inline_patterns'].extend(pattern1)
    
    # Pattern 2: tmp_dir = os.path.join(tmp_base, ...)
    if 'os.path.join(tmp_base,' in source:
        result['inline_patterns'].append('{tmp_base}/{id}')
    
    # Pattern 3: tmp_dir = os.path.join(tmp_base, operation_id)
    if 'os.path.join(tmp_base, operation_id)' in source:
        result['inline_patterns'].append('{tmp_base}/{operation_id}')
    
    return result


@settings(phases=[Phase.generate], max_examples=1)
@given(st.just(None))
def test_bug_condition_inconsistent_temp_directory_patterns(dummy):
    """
    **Property 1: Bug Condition** - Inconsistent Temp Directory Naming Patterns
    
    **Validates: Requirements 1.1, 1.2, 1.3, 1.4, 1.5, 1.6**
    
    This test verifies the EXPECTED behavior after the fix:
    - All modules should use a centralized get_terraform_temp_dir() function
    - All modules should use consistent naming patterns
    - No modules should create temp directories inline with different patterns
    
    **EXPECTED OUTCOME ON UNFIXED CODE**: This test will FAIL, confirming the bug exists.
    **EXPECTED OUTCOME ON FIXED CODE**: This test will PASS, confirming the fix works.
    """
    
    # Define the modules that create temp directories
    modules_to_check = [
        backend_dir / "src" / "services" / "deployment_service.py",
        backend_dir / "src" / "services" / "plan_preview_service.py",
        backend_dir / "src" / "services" / "plan_preview_streaming.py",
        backend_dir / "src" / "services" / "terraform_exec.py",
    ]
    
    # Analyze each module
    analysis_results = {}
    for module_path in modules_to_check:
        if module_path.exists():
            analysis_results[module_path.name] = analyze_temp_dir_creation_in_file(module_path)
    
    print("\n" + "="*80)
    print("BUG CONDITION EXPLORATION: Temp Directory Naming Patterns")
    print("="*80)
    
    # Check if centralized function exists
    centralized_exists = check_centralized_function_exists()
    print(f"\nCentralized get_terraform_temp_dir() function exists: {centralized_exists}")
    
    # Print analysis for each module
    print("\nModule Analysis:")
    print("-" * 80)
    for module_name, analysis in analysis_results.items():
        print(f"\n{module_name}:")
        print(f"  Uses centralized function: {analysis['uses_centralized_function']}")
        print(f"  Inline patterns found: {analysis['inline_patterns']}")
        print(f"  Uses tmp_base variable: {analysis['uses_tmp_base']}")
        print(f"  Uses hardcoded /tmp: {analysis['uses_hardcoded_tmp']}")
    
    # Collect all unique patterns
    all_patterns = set()
    for analysis in analysis_results.values():
        all_patterns.update(analysis['inline_patterns'])
    
    print(f"\nUnique temp directory patterns found: {len(all_patterns)}")
    for pattern in sorted(all_patterns):
        print(f"  - {pattern}")
    
    print("\n" + "="*80)
    print("EXPECTED BEHAVIOR ASSERTIONS (will fail on unfixed code):")
    print("="*80)
    
    # EXPECTED BEHAVIOR 1: Centralized function should exist
    assert centralized_exists, (
        "EXPECTED: Centralized get_terraform_temp_dir() function should exist in terraform_utils.py\n"
        "ACTUAL: Function does not exist\n"
        "This confirms the bug: no centralized function for temp directory naming"
    )
    
    # EXPECTED BEHAVIOR 2: All modules should use the centralized function
    modules_not_using_centralized = [
        name for name, analysis in analysis_results.items()
        if not analysis['uses_centralized_function']
    ]
    
    assert len(modules_not_using_centralized) == 0, (
        f"EXPECTED: All modules should use centralized get_terraform_temp_dir() function\n"
        f"ACTUAL: {len(modules_not_using_centralized)} modules do NOT use centralized function:\n"
        f"  {', '.join(modules_not_using_centralized)}\n"
        f"This confirms the bug: modules create temp directories inline with different patterns"
    )
    
    # EXPECTED BEHAVIOR 3: Should have consistent patterns (only 1 unique pattern)
    # After fix, all should use: {tmp_base}/terraform-{operation_type}-{operation_id}
    assert len(all_patterns) <= 1, (
        f"EXPECTED: All modules should use the same temp directory pattern\n"
        f"ACTUAL: Found {len(all_patterns)} different patterns:\n"
        f"  {', '.join(sorted(all_patterns))}\n"
        f"This confirms the bug: inconsistent temp directory naming patterns across modules"
    )
    
    # EXPECTED BEHAVIOR 4: No modules should use hardcoded /tmp without centralized function
    modules_with_hardcoded_tmp = [
        name for name, analysis in analysis_results.items()
        if analysis['uses_hardcoded_tmp'] and not analysis['uses_centralized_function']
    ]
    
    assert len(modules_with_hardcoded_tmp) == 0, (
        f"EXPECTED: No modules should use hardcoded /tmp paths\n"
        f"ACTUAL: {len(modules_with_hardcoded_tmp)} modules use hardcoded /tmp:\n"
        f"  {', '.join(modules_with_hardcoded_tmp)}\n"
        f"This confirms the bug: modules hardcode /tmp instead of using platform-appropriate temp base"
    )
    
    print("\n" + "="*80)
    print("ALL ASSERTIONS PASSED - Expected behavior is satisfied!")
    print("="*80)


if __name__ == "__main__":
    # Run the test manually to see the output
    test_bug_condition_inconsistent_temp_directory_patterns(None)
