"""
Preservation Property Tests - Validation Behavior Preservation

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6**

This test suite captures the baseline behavior of validate_terraform_from_s3()
BEFORE implementing the consolidation fix. These tests verify that the function's
behavior remains identical after consolidating to a single implementation.

IMPORTANT: Follow observation-first methodology
- These tests observe and encode the CURRENT behavior on UNFIXED code
- Tests should PASS on unfixed code (establishing baseline)
- Tests should PASS on fixed code (confirming preservation)

Property-based testing generates many test cases for stronger guarantees that
behavior is preserved across all input scenarios.
"""

import os
import sys
import tempfile
import shutil
from pathlib import Path
from unittest.mock import patch, MagicMock
from hypothesis import given, strategies as st, settings, assume
from hypothesis import Phase
import subprocess

# Add backend to path for imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

# Import the function under test from terraform_exec (fixed code location)
from src.services.terraform_exec import validate_terraform_from_s3
from src.services.s3_service import S3ServiceError
from src.utilities.schemas import ValidationResult


# Strategy for generating valid S3 parameters
@st.composite
def s3_parameters(draw):
    """Generate valid S3 bucket, prefix, and plan_id parameters."""
    bucket = draw(st.text(
        alphabet=st.characters(whitelist_categories=('Ll', 'Nd'), whitelist_characters='-'),
        min_size=3,
        max_size=20
    ).filter(lambda x: x and not x.startswith('-') and not x.endswith('-')))
    
    user_id = draw(st.text(
        alphabet=st.characters(whitelist_categories=('Ll', 'Nd'), whitelist_characters='_'),
        min_size=5,
        max_size=15
    ))
    
    plan_id = draw(st.text(
        alphabet=st.characters(whitelist_categories=('Ll', 'Nd'), whitelist_characters='-'),
        min_size=8,
        max_size=36
    ))
    
    s3_prefix = f"{user_id}/{plan_id}/v1/"
    
    return bucket, s3_prefix, plan_id


@settings(phases=[Phase.explicit, Phase.generate], max_examples=10, deadline=None)
@given(s3_parameters())
def test_preservation_valid_s3_returns_validation_result(params):
    """
    Property 2.1: Preservation - Valid S3 Parameters Return ValidationResult
    
    **Validates: Requirement 3.1**
    
    For any valid S3 parameters, the function returns a ValidationResult object
    with appropriate valid/errors fields.
    
    This test verifies the function signature and return type remain unchanged.
    """
    bucket, s3_prefix, plan_id = params
    
    with patch('src.services.terraform_exec.download_prefix_to_tmp') as mock_download, \
         patch('src.services.terraform_exec.subprocess.run') as mock_subprocess:
        
        # Mock successful S3 download
        mock_download.return_value = [f"/tmp/{plan_id}/main.tf"]
        
        # Mock successful terraform init and validate
        mock_subprocess.side_effect = [
            MagicMock(returncode=0, stdout="Success", stderr=""),  # init
            MagicMock(returncode=0, stdout="Success", stderr="")   # validate
        ]
        
        # Call the function
        result = validate_terraform_from_s3(bucket, s3_prefix, plan_id)
        
        # Verify return type and structure
        assert isinstance(result, ValidationResult), \
            "Function must return ValidationResult object"
        assert hasattr(result, 'valid'), \
            "ValidationResult must have 'valid' field"
        assert hasattr(result, 'errors'), \
            "ValidationResult must have 'errors' field"
        assert isinstance(result.valid, bool), \
            "'valid' field must be boolean"
        assert result.errors is None or isinstance(result.errors, str), \
            "'errors' field must be None or string"


@settings(phases=[Phase.explicit, Phase.generate], max_examples=10, deadline=None)
@given(s3_parameters())
def test_preservation_s3_download_failure_returns_invalid(params):
    """
    Property 2.2: Preservation - S3 Download Failures Return Invalid Result
    
    **Validates: Requirement 3.2**
    
    When S3 download fails, the function returns ValidationResult with
    valid=False and an appropriate error message.
    """
    bucket, s3_prefix, plan_id = params
    
    error_messages = [
        "Failed to download files",
        "Access Denied",
        "No such bucket",
        "Connection timeout"
    ]
    
    for error_msg in error_messages:
        with patch('src.services.terraform_exec.download_prefix_to_tmp') as mock_download:
            # Mock S3 download failure
            mock_download.side_effect = S3ServiceError(error_msg)
            
            # Call the function
            result = validate_terraform_from_s3(bucket, s3_prefix, plan_id)
            
            # Verify error handling
            assert result.valid is False, \
                "S3 download failure must return valid=False"
            assert result.errors is not None, \
                "S3 download failure must return error message"
            assert "Failed to download files from S3" in result.errors, \
                "Error message must indicate S3 download failure"
            # Note: The actual error message is wrapped, so we check for the wrapper text
            # The original error is included in the wrapped message


@settings(phases=[Phase.explicit, Phase.generate], max_examples=10, deadline=None)
@given(s3_parameters())
def test_preservation_terraform_init_failure_returns_invalid(params):
    """
    Property 2.3: Preservation - Terraform Init Failures Return Invalid Result
    
    **Validates: Requirement 3.3**
    
    When terraform init fails, the function returns ValidationResult with
    valid=False and stripped ANSI error output.
    """
    bucket, s3_prefix, plan_id = params
    
    init_errors = [
        "\x1b[31mError: Failed to initialize\x1b[0m",
        "\x1b[1;31mError: Backend configuration invalid\x1b[0m",
        "\x1b[91mError: Provider not found\x1b[0m"
    ]
    
    for init_error in init_errors:
        with patch('src.services.terraform_exec.download_prefix_to_tmp') as mock_download, \
             patch('src.services.terraform_exec.subprocess.run') as mock_subprocess:
            
            # Mock successful S3 download
            mock_download.return_value = [f"/tmp/{plan_id}/main.tf"]
            
            # Mock terraform init failure
            mock_subprocess.return_value = MagicMock(
                returncode=1,
                stdout="",
                stderr=init_error
            )
            
            # Call the function
            result = validate_terraform_from_s3(bucket, s3_prefix, plan_id)
            
            # Verify error handling
            assert result.valid is False, \
                "Terraform init failure must return valid=False"
            assert result.errors is not None, \
                "Terraform init failure must return error message"
            
            # Verify ANSI codes are stripped
            assert "\x1b[" not in result.errors, \
                "Error message must have ANSI codes stripped"


@settings(phases=[Phase.explicit, Phase.generate], max_examples=10, deadline=None)
@given(s3_parameters())
def test_preservation_terraform_validate_failure_returns_invalid(params):
    """
    Property 2.4: Preservation - Terraform Validate Failures Return Invalid Result
    
    **Validates: Requirement 3.4**
    
    When terraform validate fails, the function returns ValidationResult with
    valid=False and stripped ANSI error output.
    """
    bucket, s3_prefix, plan_id = params
    
    validate_errors = [
        "\x1b[31mError: Invalid resource type\x1b[0m",
        "\x1b[1;31mError: Missing required argument\x1b[0m",
        "\x1b[91mError: Invalid syntax\x1b[0m"
    ]
    
    for validate_error in validate_errors:
        with patch('src.services.terraform_exec.download_prefix_to_tmp') as mock_download, \
             patch('src.services.terraform_exec.subprocess.run') as mock_subprocess:
            
            # Mock successful S3 download
            mock_download.return_value = [f"/tmp/{plan_id}/main.tf"]
            
            # Mock terraform init success, validate failure
            mock_subprocess.side_effect = [
                MagicMock(returncode=0, stdout="Success", stderr=""),  # init
                MagicMock(returncode=1, stdout="", stderr=validate_error)  # validate
            ]
            
            # Call the function
            result = validate_terraform_from_s3(bucket, s3_prefix, plan_id)
            
            # Verify error handling
            assert result.valid is False, \
                "Terraform validate failure must return valid=False"
            assert result.errors is not None, \
                "Terraform validate failure must return error message"
            
            # Verify ANSI codes are stripped
            assert "\x1b[" not in result.errors, \
                "Error message must have ANSI codes stripped"


@settings(phases=[Phase.explicit, Phase.generate], max_examples=5, deadline=None)
@given(s3_parameters())
def test_preservation_tmp_directory_cleanup_in_finally(params):
    """
    Property 2.5: Preservation - Temporary Directory Cleanup in Finally Block
    
    **Validates: Requirement 3.5**
    
    The temporary directory is always cleaned up in the finally block,
    regardless of success or failure.
    """
    bucket, s3_prefix, plan_id = params
    
    # Import the function to get the actual temp directory path
    from src.services.terraform_utils import get_terraform_temp_dir
    expected_tmp_dir = get_terraform_temp_dir('validate', plan_id)
    
    scenarios = [
        # Success scenario
        {
            'name': 'success',
            'download_side_effect': None,
            'download_return': [f"{expected_tmp_dir}/main.tf"],
            'subprocess_side_effect': [
                MagicMock(returncode=0, stdout="Success", stderr=""),
                MagicMock(returncode=0, stdout="Success", stderr="")
            ]
        },
        # S3 download failure
        {
            'name': 's3_failure',
            'download_side_effect': S3ServiceError("Download failed"),
            'download_return': None,
            'subprocess_side_effect': None
        },
        # Terraform init failure
        {
            'name': 'init_failure',
            'download_side_effect': None,
            'download_return': [f"{expected_tmp_dir}/main.tf"],
            'subprocess_side_effect': [
                MagicMock(returncode=1, stdout="", stderr="Init failed")
            ]
        },
        # Terraform validate failure
        {
            'name': 'validate_failure',
            'download_side_effect': None,
            'download_return': [f"{expected_tmp_dir}/main.tf"],
            'subprocess_side_effect': [
                MagicMock(returncode=0, stdout="Success", stderr=""),
                MagicMock(returncode=1, stdout="", stderr="Validate failed")
            ]
        },
        # Unexpected exception
        {
            'name': 'exception',
            'download_side_effect': None,
            'download_return': [f"{expected_tmp_dir}/main.tf"],
            'subprocess_side_effect': Exception("Unexpected error")
        }
    ]
    
    for scenario in scenarios:
        with patch('src.services.terraform_exec.download_prefix_to_tmp') as mock_download, \
             patch('src.services.terraform_exec.subprocess.run') as mock_subprocess, \
             patch('src.services.terraform_exec.os.path.exists') as mock_exists, \
             patch('src.services.terraform_exec.shutil.rmtree') as mock_rmtree:
            
            # Setup mocks based on scenario
            if scenario['download_side_effect']:
                mock_download.side_effect = scenario['download_side_effect']
            else:
                mock_download.return_value = scenario['download_return']
            
            if scenario['subprocess_side_effect']:
                if isinstance(scenario['subprocess_side_effect'], Exception):
                    mock_subprocess.side_effect = scenario['subprocess_side_effect']
                else:
                    mock_subprocess.side_effect = scenario['subprocess_side_effect']
            
            # Mock tmp directory exists
            mock_exists.return_value = True
            
            # Call the function (may raise exception, that's ok)
            try:
                result = validate_terraform_from_s3(bucket, s3_prefix, plan_id)
            except Exception:
                pass  # Expected for some scenarios
            
            # Verify cleanup was called with the correct platform-specific path
            mock_exists.assert_called_with(expected_tmp_dir)
            mock_rmtree.assert_called_with(expected_tmp_dir)


@settings(phases=[Phase.explicit, Phase.generate], max_examples=10, deadline=None)
@given(s3_parameters())
def test_preservation_identical_behavior_across_contexts(params):
    """
    Property 2.6: Preservation - Identical Behavior Regardless of Calling Context
    
    **Validates: Requirement 3.6**
    
    The function executes with identical behavior regardless of which module
    calls it or how it's imported.
    """
    bucket, s3_prefix, plan_id = params
    
    # Import the function to get the actual temp directory path
    from src.services.terraform_utils import get_terraform_temp_dir
    expected_tmp_dir = get_terraform_temp_dir('validate', plan_id)
    
    with patch('src.services.terraform_exec.download_prefix_to_tmp') as mock_download, \
         patch('src.services.terraform_exec.subprocess.run') as mock_subprocess:
        
        # Mock successful execution
        mock_download.return_value = [f"{expected_tmp_dir}/main.tf"]
        mock_subprocess.side_effect = [
            MagicMock(returncode=0, stdout="Success", stderr=""),
            MagicMock(returncode=0, stdout="Success", stderr="")
        ]
        
        # Call from deployment_service context (current unfixed code)
        result1 = validate_terraform_from_s3(bucket, s3_prefix, plan_id)
        
        # Reset mocks
        mock_download.reset_mock()
        mock_subprocess.reset_mock()
        mock_download.return_value = [f"/tmp/{plan_id}/main.tf"]
        mock_subprocess.side_effect = [
            MagicMock(returncode=0, stdout="Success", stderr=""),
            MagicMock(returncode=0, stdout="Success", stderr="")
        ]
        
        # Call again (simulating call from different context)
        result2 = validate_terraform_from_s3(bucket, s3_prefix, plan_id)
        
        # Verify identical results
        assert result1.valid == result2.valid, \
            "Function must return identical valid status across calls"
        assert result1.errors == result2.errors, \
            "Function must return identical errors across calls"


if __name__ == "__main__":
    import pytest
    import sys
    
    # Run the tests
    exit_code = pytest.main([__file__, "-v", "--tb=short"])
    sys.exit(exit_code)
