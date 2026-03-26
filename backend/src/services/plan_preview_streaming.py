"""
Streaming Plan Preview Service

Executes terraform plan and yields output line-by-line for real-time display.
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
from typing import Generator, AsyncGenerator, Dict, Any
from concurrent.futures import ThreadPoolExecutor

from src.services.aws_conn import assume_role
from src.services.s3_service import download_prefix_to_tmp
from src.utilities.text_utils import strip_ansi_codes

logger = logging.getLogger(__name__)

PLAN_TIMEOUT_SECONDS = 120

# Thread pool for running blocking operations
_executor = ThreadPoolExecutor(max_workers=10)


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
) -> Generator[Dict[str, Any], None, None]:
    """
    Stream terraform plan execution line-by-line.
    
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
    
    Yields:
        Dict events for SSE streaming
    """
    tmp_dir = f"/tmp/preview-{uuid.uuid4()}"
    full_output = []  # Collect for summary parsing
    init_process = None
    plan_process = None
    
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
        
        # Shared deadline
        deadline = time.monotonic() + PLAN_TIMEOUT_SECONDS
        
        # --- Terraform Init ---
        yield {'type': 'init_start'}
        init_timeout = deadline - time.monotonic()
        
        if init_timeout <= 0:
            yield {'type': 'error', 'message': 'Plan preview timed out after 120 seconds'}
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
        
        # --- Terraform Plan ---
        yield {'type': 'plan_start'}
        plan_timeout = deadline - time.monotonic()
        
        if plan_timeout <= 0:
            yield {'type': 'error', 'message': 'Plan preview timed out after 120 seconds'}
            yield {'type': 'complete', 'success': False}
            return
        
        logger.info(f"Running terraform plan in {tmp_dir}")
        
        plan_process = subprocess.Popen(
            ["terraform", "plan", "-no-color", "-input=false"],
            cwd=tmp_dir,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        
        # Stream plan output
        if plan_process.stdout:
            for line in plan_process.stdout:
                clean_line = strip_ansi_codes(line.rstrip())
                line_type = get_line_type(clean_line)
                full_output.append(clean_line)
                yield {'type': 'output', 'line': clean_line, 'line_type': line_type}
        
        plan_process.wait(timeout=plan_timeout)
        
        # Parse summary
        full_text = '\n'.join(full_output)
        summary = parse_plan_summary(full_text)
        yield {'type': 'summary', **summary}
        
        if plan_process.returncode != 0:
            yield {'type': 'error', 'message': 'Terraform plan failed'}
            yield {'type': 'complete', 'success': False}
        else:
            yield {'type': 'complete', 'success': True}
    
    except subprocess.TimeoutExpired:
        logger.error("Terraform plan preview timed out")
        # Kill processes if they're still running
        if init_process and init_process.poll() is None:
            init_process.kill()
        if plan_process and plan_process.poll() is None:
            plan_process.kill()
        yield {'type': 'error', 'message': 'Plan preview timed out after 120 seconds'}
        yield {'type': 'complete', 'success': False}
    
    except Exception as e:
        logger.error(f"Unexpected error during plan preview: {str(e)}", exc_info=True)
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
        
        if plan_process and plan_process.poll() is None:
            try:
                plan_process.terminate()
                plan_process.wait(timeout=5)
            except Exception:
                plan_process.kill()
        
        # Cleanup temp directory
        try:
            if os.path.exists(tmp_dir):
                shutil.rmtree(tmp_dir)
                logger.info(f"Cleaned up {tmp_dir}")
        except Exception as cleanup_err:
            logger.error(f"Failed to cleanup {tmp_dir}: {cleanup_err}")



async def stream_terraform_plan_async(
    s3_prefix: str,
    role_arn: str,
    external_id: str,
    bucket: str,
) -> AsyncGenerator[Dict[str, Any], None]:
    """
    Async wrapper for stream_terraform_plan that runs in a thread pool.
    
    This prevents blocking the FastAPI event loop while terraform is running.
    The entire generator execution happens in a background thread.
    
    Args:
        s3_prefix: S3 prefix containing Terraform files
        role_arn: IAM role ARN to assume
        external_id: External ID for role assumption
        bucket: S3 bucket name
    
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
