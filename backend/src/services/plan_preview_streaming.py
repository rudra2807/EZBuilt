"""
Streaming Plan Preview Service

Executes terraform plan using centralized executor and yields output line-by-line 
for real-time display. Uses Server-Sent Events (SSE) to stream to frontend.
Runs in global thread pool to avoid blocking the event loop.
"""

import os
import logging
import shutil
import subprocess
import time
import uuid
import re
import asyncio
from typing import Generator, AsyncGenerator, Dict, Any
from concurrent.futures import ThreadPoolExecutor

from src.services.aws_conn import assume_role
from src.services.s3_service import download_prefix_to_tmp
from src.services import terraform_executor
from src.services.terraform_utils import get_terraform_temp_dir
from src.utilities.text_utils import strip_ansi_codes

logger = logging.getLogger(__name__)

PLAN_TIMEOUT_SECONDS = 120


def parse_plan_summary(output: str) -> Dict[str, int]:
    """
    Parse terraform plan output to extract summary counts.
    
    Returns:
        Dict with keys: add, change, destroy
    """
    # Match: "Plan: 5 to add, 2 to change, 1 to destroy."
    match = re.search(r'Plan: (\d+) to add, (\d+) to change, (\d+) to destroy', output)
    if match:
        return {
            'add': int(match.group(1)),
            'change': int(match.group(2)),
            'destroy': int(match.group(3))
        }
    
    # Check for no changes
    if 'No changes' in output or '0 to add, 0 to change, 0 to destroy' in output:
        return {'add': 0, 'change': 0, 'destroy': 0}
    
    return {'add': 0, 'change': 0, 'destroy': 0}


def get_line_type(line: str) -> str:
    """
    Determine the type of terraform output line for colorization.
    
    Returns:
        'create' | 'update' | 'destroy' | 'info' | 'error' | 'default'
    """
    line_stripped = line.strip()
    
    # Resource changes
    if line_stripped.startswith('+ ') or line_stripped.startswith('  + '):
        return 'create'
    elif line_stripped.startswith('~ ') or line_stripped.startswith('  ~ '):
        return 'update'
    elif line_stripped.startswith('- ') or line_stripped.startswith('  - '):
        return 'destroy'
    
    # Status messages
    elif 'Error:' in line or 'error' in line.lower():
        return 'error'
    elif line_stripped.startswith('Terraform') or 'Initializing' in line:
        return 'info'
    
    return 'default'


def stream_terraform_plan(
    s3_prefix: str,
    role_arn: str,
    external_id: str,
    bucket: str,
    plan_id: str,
) -> Generator[Dict[str, Any], None, None]:
    """
    Stream terraform plan execution line-by-line using centralized executor.
    
    Yields SSE events:
        - {'type': 'init_start'}
        - {'type': 'output', 'line': '...', 'line_type': 'create|update|destroy|info|error|default'}
        - {'type': 'summary', 'add': 5, 'change': 2, 'destroy': 0}
        - {'type': 'complete', 'success': True}
        - {'type': 'error', 'message': '...'}
    
    Args:
        s3_prefix: S3 prefix containing Terraform files
        role_arn: IAM role ARN to assume
        external_id: External ID for role assumption
        bucket: S3 bucket name
        plan_id: Unique identifier for the plan operation
    
    Yields:
        Dict events for SSE streaming
    """
    operation_id = f"preview-{plan_id}"
    tmp_dir = get_terraform_temp_dir('preview', plan_id)
    full_output = []  # Collect for summary parsing
    
    try:
        # Download files
        yield {'type': 'status', 'message': 'Downloading Terraform files from S3...'}
        logger.info(f"Downloading files from s3://{bucket}/{s3_prefix} to {tmp_dir}")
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
        
        # --- Terraform Init ---
        yield {'type': 'init_start'}
        
        init_result = terraform_executor.execute_terraform_init(
            working_dir=tmp_dir,
            env=env,
            operation_id=operation_id,
            timeout=PLAN_TIMEOUT_SECONDS // 2
        )
        
        # Stream init output from queue
        output_queue = terraform_executor.get_output_queue(operation_id)
        while not output_queue.empty():
            try:
                event = output_queue.get_nowait()
                if event['type'] == 'output':
                    line = event['line']
                    line_type = get_line_type(line)
                    yield {'type': 'output', 'line': line, 'line_type': line_type}
            except:
                break
        
        if not init_result['success']:
            yield {'type': 'error', 'message': 'Terraform init failed'}
            yield {'type': 'complete', 'success': False}
            return
        
        # --- Terraform Plan ---
        yield {'type': 'plan_start'}
        
        plan_result = terraform_executor.execute_terraform_plan(
            working_dir=tmp_dir,
            env=env,
            operation_id=operation_id,
            timeout=PLAN_TIMEOUT_SECONDS // 2
        )
        
        # Stream plan output from queue
        while not output_queue.empty():
            try:
                event = output_queue.get_nowait()
                if event['type'] == 'output':
                    line = event['line']
                    line_type = get_line_type(line)
                    full_output.append(line)
                    yield {'type': 'output', 'line': line, 'line_type': line_type}
            except:
                break
        
        # Parse summary
        full_text = '\n'.join(full_output)
        summary = parse_plan_summary(full_text)
        yield {'type': 'summary', **summary}
        
        if not plan_result['success']:
            yield {'type': 'error', 'message': 'Terraform plan failed'}
            yield {'type': 'complete', 'success': False}
        else:
            yield {'type': 'complete', 'success': True}
    
    except Exception as e:
        logger.error(f"Unexpected error during plan preview: {str(e)}", exc_info=True)
        yield {'type': 'error', 'message': str(e)}
        yield {'type': 'complete', 'success': False}
    
    finally:
        # Cleanup temp directory
        try:
            if os.path.exists(tmp_dir):
                shutil.rmtree(tmp_dir)
                logger.info(f"Cleaned up {tmp_dir}")
        except Exception as cleanup_err:
            logger.error(f"Failed to cleanup {tmp_dir}: {cleanup_err}")
        
        # Clear output queue
        terraform_executor.clear_output_queue(operation_id)



async def stream_terraform_plan_async(
    s3_prefix: str,
    role_arn: str,
    external_id: str,
    bucket: str,
    plan_id: str,
) -> AsyncGenerator[Dict[str, Any], None]:
    """
    Async wrapper for stream_terraform_plan that runs in the global thread pool.
    
    This prevents blocking the FastAPI event loop while terraform is running.
    The entire generator execution happens in a background thread.
    
    Args:
        s3_prefix: S3 prefix containing Terraform files
        role_arn: IAM role ARN to assume
        external_id: External ID for role assumption
        bucket: S3 bucket name
        plan_id: Unique identifier for the plan operation
    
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
            for event in stream_terraform_plan(
                s3_prefix=s3_prefix,
                role_arn=role_arn,
                external_id=external_id,
                bucket=bucket,
                plan_id=plan_id,
            ):
                event_queue.put(event)
        except Exception as e:
            exception_holder.append(e)
            event_queue.put({'type': 'error', 'message': str(e)})
        finally:
            event_queue.put(None)  # Signal completion
    
    # Start the thread using the global executor
    executor = terraform_executor.get_global_executor()
    future = executor.submit(run_in_thread)
    
    # Yield events from the queue
    while True:
        # Use run_in_executor to avoid blocking on queue.get()
        loop = asyncio.get_event_loop()
        event = await loop.run_in_executor(executor, event_queue.get)
        
        if event is None:
            # Generator finished
            break
        
        yield event
        
        # Check for exceptions
        if exception_holder:
            logger.error(f"Error in streaming thread: {exception_holder[0]}")
            break
