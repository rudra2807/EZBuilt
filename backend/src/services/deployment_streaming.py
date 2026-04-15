"""
Streaming Deployment Service

Monitors terraform apply/destroy execution from background tasks and yields output
line-by-line for real-time display. Uses Server-Sent Events (SSE) to stream to
frontend.
"""

import logging
import time
from typing import Generator, AsyncGenerator, Dict, Any, Literal

from src.services import terraform_executor
from src.services.streaming_utils import stream_sync_generator_async

logger = logging.getLogger(__name__)

DEPLOYMENT_TIMEOUT_SECONDS = 600  # 10 minutes for apply/destroy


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
    operation: Literal['apply', 'destroy'] = 'apply',
) -> Generator[Dict[str, Any], None, None]:
    """
    Stream terraform apply/destroy execution output from background task.
    
    This function monitors the output from the background task execution
    (execute_terraform_apply or execute_terraform_destroy) and streams it
    to the client via SSE events.
    
    Yields SSE events:
        - {'type': 'status', 'message': '...'}
        - {'type': 'init_start'}
        - {'type': 'output', 'line': '...', 'line_type': 'create|update|destroy|info|error|default'}
        - {'type': 'apply_start'} or {'type': 'destroy_start'}
        - {'type': 'complete', 'success': True}
        - {'type': 'error', 'message': '...'}
    
    Args:
        deployment_id: UUID of the deployment
        operation: 'apply' or 'destroy'
    
    Yields:
        Dict events for SSE streaming
    """
    import queue
    
    try:
        # Get the output queue for this deployment
        output_queue = terraform_executor.get_output_queue(deployment_id)
        
        yield {'type': 'status', 'message': f'Monitoring {operation} operation...'}
        
        # Track which phase we're in
        current_phase = None
        deadline = time.monotonic() + DEPLOYMENT_TIMEOUT_SECONDS
        
        # Read from the output queue
        while time.monotonic() < deadline:
            try:
                # Non-blocking get with timeout
                event = output_queue.get(timeout=1.0)
                
                if event['type'] == 'output':
                    line = event['line']
                    source = event.get('source', '')
                    
                    # Emit phase start events
                    if source == 'init' and current_phase != 'init':
                        current_phase = 'init'
                        yield {'type': 'init_start'}
                    elif source == 'apply' and current_phase != 'apply':
                        current_phase = 'apply'
                        yield {'type': 'apply_start'}
                    elif source == 'destroy' and current_phase != 'destroy':
                        current_phase = 'destroy'
                        yield {'type': 'destroy_start'}
                    
                    # Determine line type for colorization
                    line_type = get_line_type(line)
                    yield {'type': 'output', 'line': line, 'line_type': line_type}
                
            except queue.Empty:
                # No output available, continue waiting
                continue
        
        # If we reach here, we timed out
        yield {'type': 'error', 'message': f'{operation.capitalize()} monitoring timed out after {DEPLOYMENT_TIMEOUT_SECONDS} seconds'}
        yield {'type': 'complete', 'success': False}
    
    except Exception as e:
        logger.error(f"Unexpected error during {operation} streaming: {str(e)}", exc_info=True)
        yield {'type': 'error', 'message': str(e)}
        yield {'type': 'complete', 'success': False}



async def stream_terraform_deployment_async(
    deployment_id: str,
    operation: Literal['apply', 'destroy'] = 'apply',
) -> AsyncGenerator[Dict[str, Any], None]:
    """
    Async wrapper for stream_terraform_deployment that runs in a thread pool.
    
    This prevents blocking the FastAPI event loop while monitoring terraform output.
    The entire generator execution happens in a background thread.
    
    Args:
        deployment_id: UUID of the deployment
        operation: 'apply' or 'destroy'
    
    Yields:
        Dict events for SSE streaming
    """
    # Note: We don't acquire the deployment lock here because the background task
    # (execute_terraform_apply/destroy) already holds it. We're just monitoring.
    
    try:
        async for event in stream_sync_generator_async(
            lambda: stream_terraform_deployment(
                deployment_id=deployment_id,
                operation=operation,
            )
        ):
            yield event
    
    finally:
        logger.info(f"Finished streaming for deployment {deployment_id}")
