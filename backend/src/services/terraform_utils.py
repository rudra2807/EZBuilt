"""
Centralized utilities for Terraform temporary directory management.

This module provides standardized functions for creating temporary directories
used by Terraform operations, ensuring consistent naming patterns across all
execution paths.
"""

import os
import platform
import tempfile
from typing import Literal


OperationType = Literal['deploy', 'preview', 'validate']


def get_temp_base() -> str:
    """
    Get the platform-appropriate base directory for temporary files.
    
    Returns:
        str: The base temporary directory path.
             - On Windows: Uses tempfile.gettempdir()
             - On Unix systems: Uses /tmp
    """
    if platform.system() == 'Windows':
        return tempfile.gettempdir()
    else:
        return "/tmp"


def get_terraform_temp_dir(operation_type: OperationType, operation_id: str) -> str:
    """
    Get a standardized temporary directory path for Terraform operations.
    
    This function ensures consistent naming patterns across all Terraform
    execution paths, making it easier to track, debug, and manage temporary
    directories.
    
    Args:
        operation_type: The type of Terraform operation. Must be one of:
                       'deploy', 'preview', or 'validate'
        operation_id: The unique identifier for the operation (e.g., deployment_id, plan_id).
                     Must not be empty.
    
    Returns:
        str: The full path to the temporary directory in the format:
             {tmp_base}/terraform-{operation_type}-{operation_id}
    
    Raises:
        ValueError: If operation_type is not one of the allowed values or
                   if operation_id is empty.
    
    Examples:
        >>> get_terraform_temp_dir('deploy', 'abc-123')
        '/tmp/terraform-deploy-abc-123'
        
        >>> get_terraform_temp_dir('preview', 'plan-456')
        '/tmp/terraform-preview-plan-456'
    """
    # Validate operation_type
    allowed_types: tuple[OperationType, ...] = ('deploy', 'preview', 'validate')
    if operation_type not in allowed_types:
        raise ValueError(
            f"Invalid operation_type '{operation_type}'. "
            f"Must be one of: {', '.join(allowed_types)}"
        )
    
    # Validate operation_id
    if not operation_id or not operation_id.strip():
        raise ValueError("operation_id must not be empty")
    
    # Get platform-appropriate base directory
    tmp_base = get_temp_base()
    
    # Return standardized path
    return os.path.join(tmp_base, f"terraform-{operation_type}-{operation_id}")
