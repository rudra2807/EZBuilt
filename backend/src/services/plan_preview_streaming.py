"""
Streaming Plan Preview Service

Executes terraform plan using centralized executor and yields output line-by-line 
for real-time display. Uses Server-Sent Events (SSE) to stream to frontend.
Runs in global thread pool to avoid blocking the event loop.
"""

import logging
import re
from typing import Generator, AsyncGenerator, Dict, Any

from src.services import terraform_executor
from src.services.terraform_utils import get_terraform_temp_dir
from src.services.plan_preview_service import (
    prepare_preview_workspace,
    cleanup_preview_workspace,
)
from src.services.streaming_utils import stream_sync_generator_async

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
        tmp_dir, env = prepare_preview_workspace(
            s3_prefix=s3_prefix,
            role_arn=role_arn,
            external_id=external_id,
            bucket=bucket,
            plan_id=plan_id,
        )
        
        # Assume IAM role
        yield {'type': 'status', 'message': 'Assuming AWS IAM role...'}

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
        cleanup_preview_workspace(tmp_dir)
        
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
    async for event in stream_sync_generator_async(
        lambda: stream_terraform_plan(
            s3_prefix=s3_prefix,
            role_arn=role_arn,
            external_id=external_id,
            bucket=bucket,
            plan_id=plan_id,
        )
    ):
        yield event
