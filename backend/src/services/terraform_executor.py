"""
Centralized Terraform Executor Service

This module provides a single, unified execution mechanism for all Terraform operations.
It creates a global thread pool with controlled concurrency and captures output in real-time
for streaming to clients.

Key Features:
- Single global ThreadPoolExecutor(max_workers=5) shared across all modules
- Real-time output capture using subprocess.Popen() with line-by-line streaming
- Output storage in retrievable format for streaming endpoints
- Prevents duplicate executions and unlimited thread creation
"""

import os
import logging
import subprocess
import time
import queue
import threading
from typing import Dict, Any, Optional, Generator
from concurrent.futures import ThreadPoolExecutor
from src.utilities.text_utils import strip_ansi_codes

logger = logging.getLogger(__name__)

# Global thread pool - single source of truth for all Terraform execution
# Reduced from 10 to 5 to prevent resource exhaustion
_global_executor = ThreadPoolExecutor(max_workers=5)

# Output storage: deployment_id -> queue of output lines
_output_queues: Dict[str, queue.Queue] = {}
_output_locks = threading.Lock()


def get_output_queue(operation_id: str) -> queue.Queue:
    """
    Get or create an output queue for a specific operation.
    
    Args:
        operation_id: Unique identifier for the operation (deployment_id or plan_id)
    
    Returns:
        Queue for storing output lines
    """
    with _output_locks:
        if operation_id not in _output_queues:
            _output_queues[operation_id] = queue.Queue()
        return _output_queues[operation_id]


def clear_output_queue(operation_id: str):
    """
    Clear the output queue for a specific operation.
    
    Args:
        operation_id: Unique identifier for the operation
    """
    with _output_locks:
        if operation_id in _output_queues:
            del _output_queues[operation_id]


def execute_terraform_init(
    working_dir: str,
    env: Dict[str, str],
    operation_id: str,
    timeout: int = 300
) -> Dict[str, Any]:
    """
    Execute terraform init with real-time output capture.
    
    Args:
        working_dir: Directory containing Terraform files
        env: Environment variables (including AWS credentials)
        operation_id: Unique identifier for storing output
        timeout: Timeout in seconds
    
    Returns:
        Dict with keys: success (bool), returncode (int), output (str)
    """
    logger.info(f"Running terraform init in {working_dir}", extra={"operation_id": operation_id})
    
    output_queue = get_output_queue(operation_id)
    full_output = []
    
    try:
        process = subprocess.Popen(
            ["terraform", "init"],
            cwd=working_dir,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        
        # Stream output line-by-line
        if process.stdout:
            for line in process.stdout:
                clean_line = strip_ansi_codes(line.rstrip())
                full_output.append(clean_line)
                output_queue.put({'type': 'output', 'line': clean_line, 'source': 'init'})
        
        process.wait(timeout=timeout)
        
        success = process.returncode == 0
        output_text = '\n'.join(full_output)
        
        if not success:
            logger.error(f"Terraform init failed: {output_text}", extra={"operation_id": operation_id})
        
        return {
            'success': success,
            'returncode': process.returncode,
            'output': output_text
        }
    
    except subprocess.TimeoutExpired:
        logger.error(f"Terraform init timed out after {timeout} seconds", extra={"operation_id": operation_id})
        if process:
            process.kill()
        return {
            'success': False,
            'returncode': -1,
            'output': f"Terraform init timed out after {timeout} seconds"
        }
    
    except Exception as e:
        logger.error(f"Unexpected error during terraform init: {str(e)}", extra={"operation_id": operation_id}, exc_info=True)
        return {
            'success': False,
            'returncode': -1,
            'output': f"Unexpected error: {str(e)}"
        }


def execute_terraform_plan(
    working_dir: str,
    env: Dict[str, str],
    operation_id: str,
    timeout: int = 300,
    out_file: Optional[str] = None
) -> Dict[str, Any]:
    """
    Execute terraform plan with real-time output capture.
    
    Args:
        working_dir: Directory containing Terraform files
        env: Environment variables (including AWS credentials)
        operation_id: Unique identifier for storing output
        timeout: Timeout in seconds
        out_file: Optional output file for plan (e.g., 'tfplan')
    
    Returns:
        Dict with keys: success (bool), returncode (int), output (str)
    """
    command = ["terraform", "plan", "-no-color", "-input=false"]
    if out_file:
        command.extend(["-out", out_file])
    
    logger.info(f"Running terraform plan in {working_dir}", extra={"operation_id": operation_id})
    
    output_queue = get_output_queue(operation_id)
    full_output = []
    
    try:
        process = subprocess.Popen(
            command,
            cwd=working_dir,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        
        # Stream output line-by-line
        if process.stdout:
            for line in process.stdout:
                clean_line = strip_ansi_codes(line.rstrip())
                full_output.append(clean_line)
                output_queue.put({'type': 'output', 'line': clean_line, 'source': 'plan'})
        
        process.wait(timeout=timeout)
        
        success = process.returncode == 0
        output_text = '\n'.join(full_output)
        
        if not success:
            logger.error(f"Terraform plan failed: {output_text}", extra={"operation_id": operation_id})
        
        return {
            'success': success,
            'returncode': process.returncode,
            'output': output_text
        }
    
    except subprocess.TimeoutExpired:
        logger.error(f"Terraform plan timed out after {timeout} seconds", extra={"operation_id": operation_id})
        if process:
            process.kill()
        return {
            'success': False,
            'returncode': -1,
            'output': f"Terraform plan timed out after {timeout} seconds"
        }
    
    except Exception as e:
        logger.error(f"Unexpected error during terraform plan: {str(e)}", extra={"operation_id": operation_id}, exc_info=True)
        return {
            'success': False,
            'returncode': -1,
            'output': f"Unexpected error: {str(e)}"
        }


def execute_terraform_apply(
    working_dir: str,
    env: Dict[str, str],
    operation_id: str,
    timeout: int = 600,
    plan_file: Optional[str] = None
) -> Dict[str, Any]:
    """
    Execute terraform apply with real-time output capture.
    
    Args:
        working_dir: Directory containing Terraform files
        env: Environment variables (including AWS credentials)
        operation_id: Unique identifier for storing output
        timeout: Timeout in seconds
        plan_file: Optional plan file to apply (e.g., 'tfplan')
    
    Returns:
        Dict with keys: success (bool), returncode (int), output (str)
    """
    if plan_file:
        command = ["terraform", "apply", "-auto-approve", plan_file]
    else:
        command = ["terraform", "apply", "-auto-approve", "-no-color", "-input=false"]
    
    logger.info(f"Running terraform apply in {working_dir}", extra={"operation_id": operation_id})
    
    output_queue = get_output_queue(operation_id)
    full_output = []
    
    try:
        process = subprocess.Popen(
            command,
            cwd=working_dir,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        
        # Stream output line-by-line
        if process.stdout:
            for line in process.stdout:
                clean_line = strip_ansi_codes(line.rstrip())
                full_output.append(clean_line)
                output_queue.put({'type': 'output', 'line': clean_line, 'source': 'apply'})
        
        process.wait(timeout=timeout)
        
        success = process.returncode == 0
        output_text = '\n'.join(full_output)
        
        if not success:
            logger.error(f"Terraform apply failed: {output_text}", extra={"operation_id": operation_id})
        
        return {
            'success': success,
            'returncode': process.returncode,
            'output': output_text
        }
    
    except subprocess.TimeoutExpired:
        logger.error(f"Terraform apply timed out after {timeout} seconds", extra={"operation_id": operation_id})
        if process:
            process.kill()
        return {
            'success': False,
            'returncode': -1,
            'output': f"Terraform apply timed out after {timeout} seconds"
        }
    
    except Exception as e:
        logger.error(f"Unexpected error during terraform apply: {str(e)}", extra={"operation_id": operation_id}, exc_info=True)
        return {
            'success': False,
            'returncode': -1,
            'output': f"Unexpected error: {str(e)}"
        }


def execute_terraform_destroy(
    working_dir: str,
    env: Dict[str, str],
    operation_id: str,
    timeout: int = 600
) -> Dict[str, Any]:
    """
    Execute terraform destroy with real-time output capture.
    
    Args:
        working_dir: Directory containing Terraform files
        env: Environment variables (including AWS credentials)
        operation_id: Unique identifier for storing output
        timeout: Timeout in seconds
    
    Returns:
        Dict with keys: success (bool), returncode (int), output (str)
    """
    command = ["terraform", "destroy", "-auto-approve", "-no-color", "-input=false"]
    
    logger.info(f"Running terraform destroy in {working_dir}", extra={"operation_id": operation_id})
    
    output_queue = get_output_queue(operation_id)
    full_output = []
    
    try:
        process = subprocess.Popen(
            command,
            cwd=working_dir,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        
        # Stream output line-by-line
        if process.stdout:
            for line in process.stdout:
                clean_line = strip_ansi_codes(line.rstrip())
                full_output.append(clean_line)
                output_queue.put({'type': 'output', 'line': clean_line, 'source': 'destroy'})
        
        process.wait(timeout=timeout)
        
        success = process.returncode == 0
        output_text = '\n'.join(full_output)
        
        if not success:
            logger.error(f"Terraform destroy failed: {output_text}", extra={"operation_id": operation_id})
        
        return {
            'success': success,
            'returncode': process.returncode,
            'output': output_text
        }
    
    except subprocess.TimeoutExpired:
        logger.error(f"Terraform destroy timed out after {timeout} seconds", extra={"operation_id": operation_id})
        if process:
            process.kill()
        return {
            'success': False,
            'returncode': -1,
            'output': f"Terraform destroy timed out after {timeout} seconds"
        }
    
    except Exception as e:
        logger.error(f"Unexpected error during terraform destroy: {str(e)}", extra={"operation_id": operation_id}, exc_info=True)
        return {
            'success': False,
            'returncode': -1,
            'output': f"Unexpected error: {str(e)}"
        }


def get_global_executor() -> ThreadPoolExecutor:
    """
    Get the global thread pool executor.
    
    Returns:
        The shared ThreadPoolExecutor instance
    """
    return _global_executor
