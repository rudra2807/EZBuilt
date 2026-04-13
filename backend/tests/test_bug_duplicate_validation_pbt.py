"""
Bug Condition Exploration Test - Duplicate validate_terraform_from_s3 Implementation

**Validates: Requirements 1.1, 1.2, 1.3**

This test verifies the bug condition: validate_terraform_from_s3() exists in both
deployment_service.py and terraform_exec.py, and imports reference the wrong module.

CRITICAL: This test is EXPECTED TO FAIL on unfixed code.
- Test FAILURE = Bug exists (correct outcome for exploration)
- Test PASS = Bug is fixed (expected after implementing the fix)

The test encodes the EXPECTED behavior (single implementation in terraform_exec.py).
When it fails, it proves the bug exists. When it passes, it proves the bug is fixed.
"""

import ast
import os
from pathlib import Path
from hypothesis import given, strategies as st, settings
from hypothesis import Phase


def function_exists_in_file(function_name: str, file_path: str) -> bool:
    """
    Check if a function with the given name is defined in the specified file.
    
    Args:
        function_name: Name of the function to search for
        file_path: Path to the Python file to analyze
        
    Returns:
        True if the function is defined in the file, False otherwise
    """
    if not os.path.exists(file_path):
        return False
    
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            tree = ast.parse(f.read(), filename=file_path)
        
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == function_name:
                return True
        return False
    except Exception:
        return False


def imports_from_module(file_path: str, function_name: str, expected_module: str) -> bool:
    """
    Check if a file imports a specific function from the expected module.
    
    Args:
        file_path: Path to the Python file to analyze
        function_name: Name of the function being imported
        expected_module: The module path the function should be imported from
        
    Returns:
        True if the file imports the function from the expected module, False otherwise
    """
    if not os.path.exists(file_path):
        return False
    
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            tree = ast.parse(f.read(), filename=file_path)
        
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                if node.module and expected_module in node.module:
                    for alias in node.names:
                        if alias.name == function_name:
                            return True
        return False
    except Exception:
        return False


@settings(phases=[Phase.explicit, Phase.generate], max_examples=1)
@given(st.just(None))
def test_bug_condition_single_implementation(dummy):
    """
    Property 1: Bug Condition - Duplicate Implementation Detection
    
    **Validates: Requirements 1.1, 1.2, 1.3**
    
    This test verifies the EXPECTED behavior:
    - validate_terraform_from_s3 should exist ONLY in terraform_exec.py
    - validate_terraform_from_s3 should NOT exist in deployment_service.py
    - All imports should reference terraform_exec module
    
    EXPECTED OUTCOME ON UNFIXED CODE: FAIL
    - Both implementations exist (bug condition)
    - Imports reference deployment_service (wrong module)
    
    EXPECTED OUTCOME ON FIXED CODE: PASS
    - Only terraform_exec.py has the implementation
    - All imports reference terraform_exec
    """
    # Get the workspace root (backend directory is the cwd)
    workspace_root = Path(__file__).parent.parent
    
    # Define file paths
    terraform_exec_path = workspace_root / "src" / "services" / "terraform_exec.py"
    deployment_service_path = workspace_root / "src" / "services" / "deployment_service.py"
    
    files_to_check = [
        workspace_root / "src" / "apis" / "routes_requirements.py",
        workspace_root / "test" / "test_endpoint_integration.py",
        workspace_root / "test" / "test_error_scenarios.py",
        workspace_root / "test" / "test_e2e_flow.py",
        workspace_root / "test" / "manual_s3_verification.py",
    ]
    
    # EXPECTED BEHAVIOR: Function exists in terraform_exec.py
    assert function_exists_in_file(
        "validate_terraform_from_s3", 
        str(terraform_exec_path)
    ), "validate_terraform_from_s3 should exist in terraform_exec.py"
    
    # EXPECTED BEHAVIOR: Function does NOT exist in deployment_service.py
    assert not function_exists_in_file(
        "validate_terraform_from_s3", 
        str(deployment_service_path)
    ), "validate_terraform_from_s3 should NOT exist in deployment_service.py (duplicate implementation)"
    
    # EXPECTED BEHAVIOR: All files import from terraform_exec
    for file_path in files_to_check:
        if file_path.exists():
            imports_from_terraform_exec = imports_from_module(
                str(file_path),
                "validate_terraform_from_s3",
                "terraform_exec"
            )
            
            imports_from_deployment_service = imports_from_module(
                str(file_path),
                "validate_terraform_from_s3",
                "deployment_service"
            )
            
            assert imports_from_terraform_exec or not imports_from_deployment_service, \
                f"{file_path.name} should import validate_terraform_from_s3 from terraform_exec, not deployment_service"


if __name__ == "__main__":
    # Run the test directly
    test_bug_condition_single_implementation()
    print("✓ Bug condition test passed - bug is fixed!")
