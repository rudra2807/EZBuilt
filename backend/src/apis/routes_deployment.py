"""
Deployment API Endpoints

This module provides REST API endpoints for managing Terraform deployments:
- POST /api/deploy: Trigger Terraform apply operation
- POST /api/destroy: Trigger Terraform destroy operation
- GET /api/deployment/{id}/status: Get deployment status

All endpoints enforce user isolation through JWT-based authentication.
"""

import os
import logging

from fastapi import APIRouter, HTTPException, Depends, BackgroundTasks
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel
import uuid
import json
from datetime import datetime

from src.database.connection import get_db
from src.database.repositories import (
    DeploymentRepository,
    TerraformPlanRepository,
    AWSIntegrationRepository
)
from src.database.models import DeploymentStatus, IntegrationStatus
from src.services.deployment_service import execute_terraform_apply, execute_terraform_destroy
from src.services.plan_preview_service import preview_terraform_plan

logger = logging.getLogger(__name__)
from src.services.plan_preview_streaming import stream_terraform_plan_async
from src.services.deployment_streaming import stream_terraform_deployment_async
from src.services.deployment_lock import DeploymentLockManager

router = APIRouter(prefix="/api", tags=["deployment"])


# ============================================
# HELPER FUNCTIONS
# ============================================

def validate_deployment_status(deployment: 'Deployment', operation: str) -> tuple[bool, str | None]:
    """
    Validate if a deployment status allows the requested operation.
    
    Args:
        deployment: Deployment object to validate
        operation: Operation type ('deploy', 'destroy', 'apply', 'destroy_stream')
    
    Returns:
        Tuple of (is_valid, error_message):
        - is_valid: True if operation can proceed, False otherwise
        - error_message: None if valid, error message string if invalid
    """
    status = deployment.status
    
    if operation == 'apply':
        # Apply stream is only valid when deployment is in STARTED status.
        # RUNNING means another apply is in progress; terminal states cannot be re-applied.
        valid_apply_statuses = [DeploymentStatus.STARTED]
        if status not in valid_apply_statuses:
            return False, f"Cannot stream apply: current status is {status.value}, must be started"
        return True, None

    elif operation == 'destroy':
        # Destroy operation requires deployment to be in SUCCESS or DESTROY_FAILED status
        if status not in [DeploymentStatus.SUCCESS, DeploymentStatus.DESTROY_FAILED]:
            return False, f"Cannot destroy deployment: current status is {status.value}, must be success or destroy_failed"
        return True, None

    elif operation == 'destroy_stream':
        # Destroy stream is only valid when a destroy is actively in progress.
        # SUCCESS means the apply succeeded but destroy hasn't been initiated via /api/destroy.
        # FAILED means the apply failed — the deployment cannot be destroyed.
        valid_destroy_stream_statuses = [
            DeploymentStatus.STARTED,
            DeploymentStatus.RUNNING,
        ]
        if status not in valid_destroy_stream_statuses:
            return False, f"Cannot stream destroy: current status is {status.value}, a destroy operation must be initiated first"
        return True, None
    
    # Unknown operation
    return False, f"Unknown operation: {operation}"


# ============================================
# REQUEST/RESPONSE MODELS
# ============================================

class DeployRequest(BaseModel):
    """Request model for deploying Terraform infrastructure"""
    user_id: str  # Temporary: until JWT auth is implemented
    terraform_plan_id: uuid.UUID
    aws_connection_id: uuid.UUID


class DestroyRequest(BaseModel):
    """Request model for destroying Terraform infrastructure"""
    user_id: str  # Temporary: until JWT auth is implemented
    deployment_id: uuid.UUID


class DeploymentResponse(BaseModel):
    """Response model for deployment status"""
    id: uuid.UUID
    status: str
    output: str | None
    error_message: str | None
    created_at: str
    updated_at: str
    completed_at: str | None


class PlanPreviewRequest(BaseModel):
    """Request model for previewing a Terraform plan"""
    user_id: str  # Temporary: until JWT auth is implemented
    terraform_plan_id: uuid.UUID
    aws_connection_id: uuid.UUID


class PlanPreviewResponse(BaseModel):
    """Response model for plan preview"""
    success: bool
    plan_output: str


# ============================================
# DEPENDENCIES
# ============================================

async def get_current_user_id() -> str:
    """
    Extract user_id from JWT token.
    
    TODO: Implement JWT token validation and extraction.
    This is a placeholder that should be replaced with actual JWT middleware
    that validates the token and extracts the user_id (Cognito sub).
    
    Expected implementation:
    1. Extract Authorization header
    2. Validate JWT token signature
    3. Extract 'sub' claim from token
    4. Return user_id
    
    Raises:
        HTTPException: 501 Not Implemented (placeholder)
    
    Returns:
        str: User ID from JWT token
    """
    # This will be implemented with proper JWT middleware
    # For now, raise an error to indicate it needs implementation
    raise HTTPException(
        status_code=501,
        detail="JWT authentication not yet implemented"
    )


# ============================================
# ENDPOINTS
# ============================================

@router.post("/deploy", status_code=202)
async def deploy(
    request: DeployRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db)
) -> dict:
    """
    Trigger Terraform deployment.
    
    Temporary: Accepts user_id in request body until JWT auth is implemented.
    
    Flow:
    1. Get user_id from request body (temporary workaround)
    2. Validate terraform_plan ownership and existence
    3. Validate aws_connection ownership, existence, and status
    4. Create deployment record with status STARTED
    5. Enqueue background task for Terraform execution
    6. Return deployment_id with 202 Accepted
    
    Args:
        request: Deploy request with user_id, terraform_plan_id and aws_connection_id
        background_tasks: FastAPI background tasks manager
        db: Database session (dependency)
    
    Returns:
        dict: Response with deployment_id, status, and message
    
    Raises:
        HTTPException 404: Terraform plan or AWS connection not found
        HTTPException 400: AWS connection not in connected status
    """
    # Temporary: Get user_id from request body
    user_id = request.user_id
    
    # Validate terraform_plan ownership
    plan_repo = TerraformPlanRepository(db)
    plan = await plan_repo.get_plan(request.terraform_plan_id)
    
    if not plan:
        raise HTTPException(
            status_code=404,
            detail="Terraform plan not found"
        )
    
    if plan.user_id != user_id:
        raise HTTPException(
            status_code=404,
            detail="Terraform plan not found or does not belong to user"
        )
    
    # Validate aws_connection ownership and status
    aws_repo = AWSIntegrationRepository(db)
    aws_conn = await aws_repo.get_by_external_id(str(request.aws_connection_id))
    
    # Try to get by ID if external_id lookup fails
    if not aws_conn:
        # Query by ID directly
        from sqlalchemy import select
        from src.database.models import AWSIntegration
        result = await db.execute(
            select(AWSIntegration).where(AWSIntegration.id == request.aws_connection_id)
        )
        aws_conn = result.scalar_one_or_none()
    
    if not aws_conn:
        raise HTTPException(
            status_code=404,
            detail="AWS connection not found"
        )
    
    if aws_conn.user_id != user_id:
        raise HTTPException(
            status_code=404,
            detail="AWS connection not found or does not belong to user"
        )
    
    if aws_conn.status != IntegrationStatus.CONNECTED:
        raise HTTPException(
            status_code=400,
            detail=f"AWS connection status is {aws_conn.status.value}, must be connected"
        )
    
    # Check for concurrent operations on the same plan
    deployment_repo = DeploymentRepository(db)
    running_deployments = await deployment_repo.get_running_deployments_for_plan(
        terraform_plan_id=request.terraform_plan_id,
        user_id=user_id
    )
    
    if running_deployments:
        # Get the status of the first running deployment
        running_status = running_deployments[0].status.value
        raise HTTPException(
            status_code=409,
            detail=f"Cannot start deployment: another deployment for this plan is currently running (status: {running_status})"
        )
    
    # Note: Deployments with ROLLED_BACK, FAILED, or DESTROY_FAILED status can be re-deployed
    # by creating a new deployment record. The old deployment record remains for audit purposes.
    
    # Create deployment record
    deployment = await deployment_repo.create(
        user_id=user_id,
        terraform_plan_id=request.terraform_plan_id,
        aws_connection_id=request.aws_connection_id
    )
    
    # Check if deployment is already locked
    lock_manager = DeploymentLockManager.get_instance()
    if lock_manager.is_locked(deployment.id):
        raise HTTPException(
            status_code=409,
            detail="Another operation is already in progress for this deployment"
        )
    
    # Enqueue background task
    background_tasks.add_task(
        execute_terraform_apply,
        deployment_id=deployment.id,
        terraform_plan_id=plan.id,
        s3_prefix=plan.s3_prefix,
        role_arn=aws_conn.role_arn,
        external_id=aws_conn.external_id,
        db=db
    )
    
    return {
        "deployment_id": str(deployment.id),
        "status": "started",
        "message": "Deployment started in background"
    }


@router.post("/destroy", status_code=202)
async def destroy(
    request: DestroyRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db)
) -> dict:
    """
    Trigger Terraform destroy operation.
    
    Temporary: Accepts user_id in request body until JWT auth is implemented.
    
    Flow:
    1. Get user_id from request body (temporary workaround)
    2. Validate deployment ownership and existence
    3. Validate deployment status is SUCCESS
    4. Update deployment status to STARTED
    5. Enqueue background task for Terraform destroy
    6. Return 202 Accepted
    
    Args:
        request: Destroy request with user_id and deployment_id
        background_tasks: FastAPI background tasks manager
        db: Database session (dependency)
    
    Returns:
        dict: Response with deployment_id, status, and message
    
    Raises:
        HTTPException 404: Deployment not found
        HTTPException 403: Deployment does not belong to user
        HTTPException 400: Deployment status is not SUCCESS
    """
    # Temporary: Get user_id from request body
    user_id = request.user_id
    
    # Validate deployment ownership
    deployment_repo = DeploymentRepository(db)
    deployment = await deployment_repo.get_by_id(request.deployment_id, user_id)
    
    if not deployment:
        # Check if deployment exists at all (for proper error message)
        from sqlalchemy import select
        from src.database.models import Deployment
        result = await db.execute(
            select(Deployment).where(Deployment.id == request.deployment_id)
        )
        exists = result.scalar_one_or_none()
        
        if exists:
            raise HTTPException(
                status_code=403,
                detail="Deployment not found or does not belong to user"
            )
        else:
            raise HTTPException(
                status_code=404,
                detail="Deployment not found"
            )
    
    # Validate deployment status
    is_valid, error_message = validate_deployment_status(deployment, 'destroy')
    if not is_valid:
        raise HTTPException(
            status_code=409,
            detail=error_message
        )
    
    # Check if deployment is already locked
    lock_manager = DeploymentLockManager.get_instance()
    if lock_manager.is_locked(request.deployment_id):
        raise HTTPException(
            status_code=409,
            detail="Another operation is already in progress for this deployment"
        )
    
    # Update status to STARTED and mark as destroy operation
    await deployment_repo.update_status(
        request.deployment_id, DeploymentStatus.STARTED, operation='destroy'
    )

    # Get AWS connection details
    from sqlalchemy import select
    from src.database.models import AWSIntegration
    result = await db.execute(
        select(AWSIntegration).where(AWSIntegration.id == deployment.aws_connection_id)
    )
    aws_conn = result.scalar_one_or_none()
    
    if not aws_conn:
        raise HTTPException(
            status_code=400,
            detail="AWS connection not found for this deployment"
        )
    
    # Enqueue background task
    background_tasks.add_task(
        execute_terraform_destroy,
        deployment_id=deployment.id,
        role_arn=aws_conn.role_arn,
        external_id=aws_conn.external_id,
        db=db
    )
    
    return {
        "deployment_id": str(deployment.id),
        "status": "started",
        "message": "Destroy started in background"
    }


@router.get("/deployment/{deployment_id}/status")
async def get_deployment_status(
    deployment_id: uuid.UUID,
    user_id: str,  # Temporary: from query param until JWT auth is implemented
    db: AsyncSession = Depends(get_db)
) -> DeploymentResponse:
    """
    Get deployment status and details.
    
    Flow:
    1. Extract user_id from JWT token
    2. Validate deployment ownership and existence
    3. Return deployment details
    
    Args:
        deployment_id: UUID of the deployment
        user_id: User ID extracted from JWT token (dependency)
        db: Database session (dependency)
    
    Returns:
        DeploymentResponse: Deployment details including status, output, and timestamps
    
    Raises:
        HTTPException 404: Deployment not found
        HTTPException 403: Deployment does not belong to user
    """
    deployment_repo = DeploymentRepository(db)
    deployment = await deployment_repo.get_by_id(deployment_id, user_id)
    
    if not deployment:
        # Check if deployment exists at all (for proper error message)
        from sqlalchemy import select
        from src.database.models import Deployment
        result = await db.execute(
            select(Deployment).where(Deployment.id == deployment_id)
        )
        exists = result.scalar_one_or_none()
        
        if exists:
            raise HTTPException(
                status_code=403,
                detail="Deployment not found or does not belong to user"
            )
        else:
            raise HTTPException(
                status_code=404,
                detail="Deployment not found"
            )
    
    return DeploymentResponse(
        id=deployment.id,
        status=deployment.status.value,
        output=deployment.output,
        error_message=deployment.error_message,
        created_at=deployment.created_at.isoformat(),
        updated_at=deployment.updated_at.isoformat(),
        completed_at=deployment.completed_at.isoformat() if deployment.completed_at else None
    )


@router.post("/terraform-plan-preview", response_model=PlanPreviewResponse)
async def terraform_plan_preview(
    request: PlanPreviewRequest,
    db: AsyncSession = Depends(get_db),
) -> PlanPreviewResponse:
    """
    Run terraform plan and return the output synchronously.

    Temporary: Accepts user_id in request body until JWT auth is implemented.

    Flow:
    1. Validate terraform_plan ownership and existence → 404 on failure
    2. Validate aws_connection ownership, existence, and status → 400 on failure
    3. Call preview_terraform_plan synchronously
    4. Return HTTP 200 with success flag and plan output

    Args:
        request: Preview request with user_id, terraform_plan_id and aws_connection_id
        db: Database session (dependency)

    Returns:
        PlanPreviewResponse: Always HTTP 200; success=false for service-level failures

    Raises:
        HTTPException 404: Terraform plan not found or does not belong to user
        HTTPException 400: AWS connection not found, wrong user, or not connected
        HTTPException 500: S3 bucket not configured
    """
    user_id = request.user_id

    # Validate terraform_plan ownership
    plan_repo = TerraformPlanRepository(db)
    plan = await plan_repo.get_plan(request.terraform_plan_id)

    if not plan or plan.user_id != user_id:
        raise HTTPException(
            status_code=404,
            detail="Terraform plan not found or does not belong to user"
        )

    # Validate aws_connection ownership and status
    aws_repo = AWSIntegrationRepository(db)
    aws_conn = await aws_repo.get_by_external_id(str(request.aws_connection_id))

    # Try to get by ID if external_id lookup fails
    if not aws_conn:
        from sqlalchemy import select
        from src.database.models import AWSIntegration
        result = await db.execute(
            select(AWSIntegration).where(AWSIntegration.id == request.aws_connection_id)
        )
        aws_conn = result.scalar_one_or_none()

    if not aws_conn or aws_conn.user_id != user_id:
        raise HTTPException(
            status_code=400,
            detail="AWS connection not found or does not belong to user"
        )

    if aws_conn.status != IntegrationStatus.CONNECTED:
        raise HTTPException(
            status_code=400,
            detail=f"AWS connection status is {aws_conn.status.value}, must be connected"
        )

    # Resolve S3 bucket
    bucket = os.environ.get("EZBUILT_TERRAFORM_SOURCE_BUCKET")
    if not bucket:
        raise HTTPException(
            status_code=500,
            detail="EZBUILT_TERRAFORM_SOURCE_BUCKET environment variable not set"
        )

    # Run terraform plan synchronously
    result = preview_terraform_plan(
        s3_prefix=plan.s3_prefix,
        role_arn=aws_conn.role_arn,
        external_id=aws_conn.external_id,
        bucket=bucket,
        plan_id=str(request.terraform_plan_id),
    )

    return PlanPreviewResponse(success=result.success, plan_output=result.plan_output)


@router.get("/terraform-plan-stream")
async def terraform_plan_stream(
    terraform_plan_id: str,
    aws_connection_id: str,
    user_id: str,  # Temporary: from query param until JWT auth is implemented
    db: AsyncSession = Depends(get_db),
):
    """
    Stream terraform plan execution in real-time using Server-Sent Events (SSE).
    
    Temporary: Accepts user_id in query param until JWT auth is implemented.
    
    Flow:
    1. Validate terraform_plan ownership and existence → 404 on failure
    2. Validate aws_connection ownership, existence, and status → 400 on failure
    3. Stream terraform plan output line-by-line
    4. Send structured events: init_start, output, summary, complete, error
    
    Args:
        terraform_plan_id: UUID of the terraform plan
        aws_connection_id: UUID of the AWS connection
        user_id: User ID (temporary workaround)
        db: Database session (dependency)
    
    Returns:
        StreamingResponse: SSE stream with terraform plan output
    
    Raises:
        HTTPException 404: Terraform plan not found or does not belong to user
        HTTPException 400: AWS connection not found, wrong user, or not connected
        HTTPException 500: S3 bucket not configured
    """
    # Validate terraform_plan ownership
    plan_repo = TerraformPlanRepository(db)
    try:
        plan_uuid = uuid.UUID(terraform_plan_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid terraform_plan_id format")
    
    plan = await plan_repo.get_plan(plan_uuid)
    
    if not plan or plan.user_id != user_id:
        raise HTTPException(
            status_code=404,
            detail="Terraform plan not found or does not belong to user"
        )
    
    # Validate aws_connection ownership and status
    aws_repo = AWSIntegrationRepository(db)
    try:
        conn_uuid = uuid.UUID(aws_connection_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid aws_connection_id format")
    
    aws_conn = await aws_repo.get_by_external_id(str(conn_uuid))
    
    # Try to get by ID if external_id lookup fails
    if not aws_conn:
        from sqlalchemy import select
        from src.database.models import AWSIntegration
        result = await db.execute(
            select(AWSIntegration).where(AWSIntegration.id == conn_uuid)
        )
        aws_conn = result.scalar_one_or_none()
    
    if not aws_conn or aws_conn.user_id != user_id:
        raise HTTPException(
            status_code=400,
            detail="AWS connection not found or does not belong to user"
        )
    
    if aws_conn.status != IntegrationStatus.CONNECTED:
        raise HTTPException(
            status_code=400,
            detail=f"AWS connection status is {aws_conn.status.value}, must be connected"
        )
    
    # Resolve S3 bucket
    bucket = os.environ.get("EZBUILT_TERRAFORM_SOURCE_BUCKET")
    if not bucket:
        raise HTTPException(
            status_code=500,
            detail="EZBUILT_TERRAFORM_SOURCE_BUCKET environment variable not set"
        )
    
    # Create SSE event generator
    async def event_generator():
        """Generate SSE events from terraform plan stream"""
        try:
            async for event in stream_terraform_plan_async(
                s3_prefix=plan.s3_prefix,
                role_arn=aws_conn.role_arn,
                external_id=aws_conn.external_id,
                bucket=bucket,
                plan_id=terraform_plan_id,
            ):
                # Format as SSE event
                yield f"data: {json.dumps(event)}\n\n"
        except Exception as e:
            # Send error event
            error_event = {'type': 'error', 'message': str(e)}
            yield f"data: {json.dumps(error_event)}\n\n"
    
    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  # Disable nginx buffering
        }
    )



@router.get("/deployment-stream")
async def deployment_stream(
    deployment_id: str,
    operation: str,  # 'apply' or 'destroy'
    user_id: str,  # Temporary: from query param until JWT auth is implemented
    db: AsyncSession = Depends(get_db),
):
    """
    Stream terraform apply/destroy execution in real-time using Server-Sent Events (SSE).
    
    Temporary: Accepts user_id in query param until JWT auth is implemented.
    
    Flow:
    1. Validate deployment ownership and existence → 404 on failure
    2. Get terraform plan and AWS connection details
    3. Stream terraform apply/destroy output line-by-line
    4. Send structured events: init_start, output, apply_start/destroy_start, complete, error
    
    Args:
        deployment_id: UUID of the deployment
        operation: 'apply' or 'destroy'
        user_id: User ID (temporary workaround)
        db: Database session (dependency)
    
    Returns:
        StreamingResponse: SSE stream with terraform output
    
    Raises:
        HTTPException 404: Deployment not found or does not belong to user
        HTTPException 400: Invalid operation or deployment status
        HTTPException 500: S3 bucket not configured
    """
    # Validate operation
    if operation not in ['apply', 'destroy']:
        raise HTTPException(status_code=400, detail="Operation must be 'apply' or 'destroy'")
    
    # Validate deployment ownership
    deployment_repo = DeploymentRepository(db)
    try:
        deployment_uuid = uuid.UUID(deployment_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid deployment_id format")
    
    deployment = await deployment_repo.get_by_id(deployment_uuid, user_id)
    
    if not deployment:
        raise HTTPException(
            status_code=404,
            detail="Deployment not found or does not belong to user"
        )
    
    # Get terraform plan
    plan_repo = TerraformPlanRepository(db)
    plan = await plan_repo.get_plan(deployment.terraform_plan_id)
    
    if not plan:
        raise HTTPException(
            status_code=404,
            detail="Terraform plan not found for this deployment"
        )
    
    # Get AWS connection
    from sqlalchemy import select
    from src.database.models import AWSIntegration
    result = await db.execute(
        select(AWSIntegration).where(AWSIntegration.id == deployment.aws_connection_id)
    )
    aws_conn = result.scalar_one_or_none()
    
    if not aws_conn:
        raise HTTPException(
            status_code=404,
            detail="AWS connection not found for this deployment"
        )
    
    # Validate deployment status for the requested operation
    if operation == 'apply':
        is_valid, error_message = validate_deployment_status(deployment, 'apply')
    else:  # operation == 'destroy'
        is_valid, error_message = validate_deployment_status(deployment, 'destroy_stream')
    
    if not is_valid:
        raise HTTPException(
            status_code=409,
            detail=error_message
        )
    
    # Check if deployment is already locked (background task running)
    lock_manager = DeploymentLockManager.get_instance()
    is_locked = lock_manager.is_locked(deployment_uuid)
    
    # Define terminal states that should not trigger new execution
    terminal_states = [
        DeploymentStatus.SUCCESS,
        DeploymentStatus.FAILED,
        DeploymentStatus.ROLLED_BACK,
        DeploymentStatus.ROLLBACK_FAILED,
        DeploymentStatus.DESTROYED,
        DeploymentStatus.DESTROY_FAILED
    ]
    
    # If deployment is in terminal state, return stored output immediately
    if deployment.status in terminal_states:
        logger.info(f"Deployment {deployment_id} is in terminal state {deployment.status.value}, returning stored output")
        
        async def terminal_event_generator():
            """Generate SSE events from stored deployment output"""
            # Send status event
            yield f"data: {json.dumps({'type': 'status', 'message': f'Deployment {deployment.status.value}'})}\n\n"
            
            # Send stored output if available
            if deployment.output:
                lines = deployment.output.split('\n')
                for line in lines:
                    if line.strip():
                        yield f"data: {json.dumps({'type': 'output', 'line': line, 'line_type': 'default'})}\n\n"
            
            # Send error message if available
            if deployment.error_message:
                yield f"data: {json.dumps({'type': 'error', 'message': deployment.error_message})}\n\n"
            
            # Send complete event
            success = deployment.status in [DeploymentStatus.SUCCESS, DeploymentStatus.DESTROYED]
            yield f"data: {json.dumps({'type': 'complete', 'success': success})}\n\n"
        
        return StreamingResponse(
            terminal_event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            }
        )
    
    # Only trigger background task if deployment is in STARTED status and not locked
    if not is_locked and deployment.status == DeploymentStatus.STARTED:
        logger.info(f"No background task running for deployment {deployment_id}, triggering one")
        
        # Trigger background task based on operation using asyncio.create_task
        import asyncio
        if operation == 'apply':
            asyncio.create_task(
                execute_terraform_apply(
                    deployment_id=deployment.id,
                    terraform_plan_id=plan.id,
                    s3_prefix=plan.s3_prefix,
                    role_arn=aws_conn.role_arn,
                    external_id=aws_conn.external_id,
                    db=db
                )
            )
        else:  # destroy
            asyncio.create_task(
                execute_terraform_destroy(
                    deployment_id=deployment.id,
                    role_arn=aws_conn.role_arn,
                    external_id=aws_conn.external_id,
                    db=db
                )
            )
        
        # Give the background task a moment to start
        await asyncio.sleep(0.5)
    elif is_locked:
        # Deployment is already running, just connect to the stream
        logger.info(f"Deployment {deployment_id} is already running, connecting to stream")
    
    # Resolve S3 bucket
    bucket = os.environ.get("EZBUILT_TERRAFORM_SOURCE_BUCKET")
    if not bucket:
        raise HTTPException(
            status_code=500,
            detail="EZBUILT_TERRAFORM_SOURCE_BUCKET environment variable not set"
        )
    
    # Create SSE event generator
    async def event_generator():
        """Generate SSE events from terraform deployment stream"""
        try:
            async for event in stream_terraform_deployment_async(
                deployment_id=str(deployment.id),
                s3_prefix=plan.s3_prefix,
                role_arn=aws_conn.role_arn,
                external_id=aws_conn.external_id,
                bucket=bucket,
                operation=operation,  # type: ignore
            ):
                # Format as SSE event
                yield f"data: {json.dumps(event)}\n\n"
        except Exception as e:
            # Send error event
            error_event = {'type': 'error', 'message': str(e)}
            yield f"data: {json.dumps(error_event)}\n\n"
    
    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  # Disable nginx buffering
        }
    )
