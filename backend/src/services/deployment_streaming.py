"""
Streaming Deployment Service

Executes terraform apply/destroy and yields output line-by-line for real-time display.
Uses Server-Sent Events (SSE) to stream to frontend.
Runs in thread pool to avoid blocking the event loop.
"""

import os
import logging
import shutil
import subprocess
import time
import uuid
import re
import asyncio
from typing import Generator, AsyncGenerator, Dict, Any, Literal
from concurrent.futures import ThreadPoolExecutor

from src.services.aws_conn import assume_role
from src.services.s3_service import download_prefix_to_tmp
from src.utilities.text_utils import strip_ansi_codes

logger = logging.getLogger(__name__)

DEPLOYMENT_TIMEOUT_SECONDS = 600  # 10 minutes for apply/destroy

# Thread pool for running blocking operations
_executor = ThreadPoolExecutor(max_workers=10)


def get_line_type(line: str) -> str:
    """
    Determine the type of terraform output line for colorization.
    
    Returns:
        'create' | 'update' | 'destroy' | 'info' | 'error' | 'default'
    """
    line_stripped = line.strip()
    
    # Resource changes
    if ('will be created' in line or 'Creating...' in line or 
        'Creation complete' in line or line_stripped.startswith('+ ')):
        return 'create'
    elif ('will be updated' in line or 'Modifying...' in line or 
          'Modifications complete' in line or line_stripped.startswith('~ ')):
        return 'update'
    elif ('will be destroyed' in line or 'Destroying...' in line or 
          'Destruction complete' in line or line_stripped.startswith('- ')):
        return 'destroy'
    
    # Status messages
    elif 'Error:' in line or 'error' in line.lower() or 'failed' in line.lower():
        return 'error'
    elif ('Terraform' in line or 'Initializing' in line or 
          'Plan:' in line or 'Apply complete!' in line or 'Destroy complete!' in line):
        return 'info'
    
    return 'default'


def stream_terraform_deployment(
    deployment_id: str,
    s3_prefix: str,
    role_arn: str,
    external_id: str,
    bucket: str,
    operation: Literal['apply', 'destroy'] = 'apply',
) -> Generator[Dict[str, Any], None, None]:
    """
    Stream terraform apply/destroy execution line-by-line.
    
    Yields SSE events:
        - {'type': 'status', 'message': '...'}
        - {'type': 'init_start'}
        - {'type': 'output', 'line': '...', 'line_type': 'create|update|destroy|info|error|default'}
        - {'type': 'apply_start'} or {'type': 'destroy_start'}
        - {'type': 'complete', 'success': True}
        - {'type': 'error', 'message': '...'}
    
    Args:
        deployment_id: UUID of the deployment
        s3_prefix: S3 prefix containing Terraform files
        role_arn: IAM role ARN to assume
        external_id: External ID for role assumption
        bucket: S3 bucket name
        operation: 'apply' or 'destroy'
    
    Yields:
        Dict events for SSE streaming
    """
    tmp_dir = f"/tmp/deploy-{deployment_id}"
    init_process = None
    operation_process = None
    
    try:
        # Download files (only for apply, destroy uses existing state)
        if operation == 'apply':
            yield {'type': 'status', 'message': 'Downloading Terraform files from S3...'}
            logger.info(f"Downloading files from s3://{bucket}/{s3_prefix} to {tmp_dir}")
            download_prefix_to_tmp(bucket, s3_prefix, tmp_dir)
        else:
            # For destroy, we need to download the state files
            yield {'type': 'status', 'message': 'Downloading Terraform state from S3...'}
            logger.info(f"Downloading state from s3://{bucket}/{s3_prefix} to {tmp_dir}")
            download_prefix_to_tmp(bucket, s3_prefix, tmp_dir)
        
        # Assume IAM role
        yield {'type': 'status', 'message': 'Assuming AWS IAM role...'}
        logger.info(f"Assuming role {role_arn}")
        creds = assume_role(role_arn, external_id)
        
        env = os.environ.copy()
        env.update({
            "AWS_ACCESS_KEY_ID": creds["AccessKeyId"],
            "AWS_SECRET_ACCESS_KEY": creds["SecretAccessKey"],
            "AWS_SESSION_TOKEN": creds["SessionToken"],
        })
        
        # Shared deadline
        deadline = time.monotonic() + DEPLOYMENT_TIMEOUT_SECONDS
        
        # --- Terraform Init ---
        yield {'type': 'init_start'}
        init_timeout = deadline - time.monotonic()
        
        if init_timeout <= 0:
            yield {'type': 'error', 'message': f'{operation.capitalize()} timed out after {DEPLOYMENT_TIMEOUT_SECONDS} seconds'}
            yield {'type': 'complete', 'success': False}
            return
        
        logger.info(f"Running terraform init in {tmp_dir}")
        
        init_process = subprocess.Popen(
            ["terraform", "init"],
            cwd=tmp_dir,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        
        # Stream init output
        if init_process.stdout:
            for line in init_process.stdout:
                clean_line = strip_ansi_codes(line.rstrip())
                line_type = get_line_type(clean_line)
                yield {'type': 'output', 'line': clean_line, 'line_type': line_type}
        
        init_process.wait(timeout=init_timeout)
        
        if init_process.returncode != 0:
            yield {'type': 'error', 'message': 'Terraform init failed'}
            yield {'type': 'complete', 'success': False}
            return
        
        # --- Terraform Apply/Destroy ---
        if operation == 'apply':
            yield {'type': 'apply_start'}
            command = ["terraform", "apply", "-auto-approve", "-no-color", "-input=false"]
        else:
            yield {'type': 'destroy_start'}
            command = ["terraform", "destroy", "-auto-approve", "-no-color", "-input=false"]
        
        operation_timeout = deadline - time.monotonic()
        
        if operation_timeout <= 0:
            yield {'type': 'error', 'message': f'{operation.capitalize()} timed out after {DEPLOYMENT_TIMEOUT_SECONDS} seconds'}
            yield {'type': 'complete', 'success': False}
            return
        
        logger.info(f"Running terraform {operation} in {tmp_dir}")
        
        operation_process = subprocess.Popen(
            command,
            cwd=tmp_dir,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        
        # Stream operation output
        if operation_process.stdout:
            for line in operation_process.stdout:
                clean_line = strip_ansi_codes(line.rstrip())
                line_type = get_line_type(clean_line)
                yield {'type': 'output', 'line': clean_line, 'line_type': line_type}
        
        operation_process.wait(timeout=operation_timeout)
        
        if operation_process.returncode != 0:
            yield {'type': 'error', 'message': f'Terraform {operation} failed'}
            yield {'type': 'complete', 'success': False}
        else:
            yield {'type': 'complete', 'success': True}
    
    except subprocess.TimeoutExpired:
        logger.error(f"Terraform {operation} timed out")
        # Kill processes if they're still running
        if init_process and init_process.poll() is None:
            init_process.kill()
        if operation_process and operation_process.poll() is None:
            operation_process.kill()
        yield {'type': 'error', 'message': f'{operation.capitalize()} timed out after {DEPLOYMENT_TIMEOUT_SECONDS} seconds'}
        yield {'type': 'complete', 'success': False}
    
    except Exception as e:
        logger.error(f"Unexpected error during {operation}: {str(e)}", exc_info=True)
        yield {'type': 'error', 'message': str(e)}
        yield {'type': 'complete', 'success': False}
    
    finally:
        # Ensure processes are terminated
        if init_process and init_process.poll() is None:
            try:
                init_process.terminate()
                init_process.wait(timeout=5)
            except Exception:
                init_process.kill()
        
        if operation_process and operation_process.poll() is None:
            try:
                operation_process.terminate()
                operation_process.wait(timeout=5)
            except Exception:
                operation_process.kill()
        
        # Cleanup temp directory
        try:
            if os.path.exists(tmp_dir):
                shutil.rmtree(tmp_dir)
                logger.info(f"Cleaned up {tmp_dir}")
        except Exception as cleanup_err:
            logger.error(f"Failed to cleanup {tmp_dir}: {cleanup_err}")



async def stream_terraform_deployment_async(
    deployment_id: str,
    s3_prefix: str,
    role_arn: str,
    external_id: str,
    bucket: str,
    operation: Literal['apply', 'destroy'] = 'apply',
) -> AsyncGenerator[Dict[str, Any], None]:
    """
    Async wrapper for stream_terraform_deployment that runs in a thread pool.
    
    This prevents blocking the FastAPI event loop while terraform is running.
    The entire generator execution happens in a background thread.
    
    Args:
        deployment_id: UUID of the deployment
        s3_prefix: S3 prefix containing Terraform files
        role_arn: IAM role ARN to assume
        external_id: External ID for role assumption
        bucket: S3 bucket name
        operation: 'apply' or 'destroy'
    
    Yields:
        Dict events for SSE streaming
    """
    import queue
    import threading
    
    # Queue to pass events from thread to async generator
    event_queue = queue.Queue()
    exception_holder = []
    
    def run_in_thread():
        """Run the synchronous generator in a background thread"""
        try:
            for event in stream_terraform_deployment(
                deployment_id=deployment_id,
                s3_prefix=s3_prefix,
                role_arn=role_arn,
                external_id=external_id,
                bucket=bucket,
                operation=operation,
            ):
                event_queue.put(event)
        except Exception as e:
            exception_holder.append(e)
            event_queue.put({'type': 'error', 'message': str(e)})
        finally:
            event_queue.put(None)  # Signal completion
    
    # Start the thread
    thread = threading.Thread(target=run_in_thread, daemon=True)
    thread.start()
    
    # Yield events from the queue
    while True:
        # Use run_in_executor to avoid blocking on queue.get()
        loop = asyncio.get_event_loop()
        event = await loop.run_in_executor(_executor, event_queue.get)
        
        if event is None:
            # Generator finished
            break
        
        yield event
        
        # Check for exceptions
        if exception_holder:
            logger.error(f"Error in streaming thread: {exception_holder[0]}")
            break
