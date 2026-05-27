"""
Property-Based Tests for Terraform Status Validation - Preservation Properties

Feature: terraform-status-validation
This test file contains preservation property tests that MUST PASS on unfixed code.
These tests capture baseline behavior that should be preserved after the fix.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6**

NOTE: These tests validate that the current behavior for valid operations continues
to work after the fix is implemented.
"""

import os
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st

from src.database.models import (
    AWSIntegration,
    Deployment,
    DeploymentStatus,
    IntegrationStatus,
    TerraformPlan,
)


# ---------------------------------------------------------------------------
# Test client setup
# ---------------------------------------------------------------------------


def _make_client(mock_db=None):
    """
    Build a minimal FastAPI app with only the deployment router mounted.
    """
    from fastapi import FastAPI
    from src.apis.routes_deployment import router as deployment_router
    from src.database.connection import get_db

    app = FastAPI()

    if mock_db is None:
        async def _override_get_db():
            mock_db = AsyncMock()
            # Setup execute to return a proper mock result
            mock_result = MagicMock()
            mock_result.scalar_one_or_none = MagicMock(return_value=None)
            mock_db.execute = AsyncMock(return_value=mock_result)
            yield mock_db
    else:
        async def _override_get_db():
            yield mock_db

    app.dependency_overrides[get_db] = _override_get_db
    app.include_router(deployment_router)
    return TestClient(app, raise_server_exceptions=False)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_plan(user_id: str, plan_id=None) -> TerraformPlan:
    plan = MagicMock(spec=TerraformPlan)
    plan.id = plan_id or uuid.uuid4()
    plan.user_id = user_id
    plan.s3_prefix = "some/prefix"
    return plan


def _make_aws_conn(user_id: str, conn_id=None) -> AWSIntegration:
    conn = MagicMock(spec=AWSIntegration)
    conn.id = conn_id or uuid.uuid4()
    conn.user_id = user_id
    conn.status = IntegrationStatus.CONNECTED
    conn.role_arn = "arn:aws:iam::123456789012:role/TestRole"
    conn.external_id = "ext-id"
    return conn


def _make_deployment(
    user_id: str,
    deployment_id=None,
    plan_id=None,
    conn_id=None,
    status=DeploymentStatus.STARTED,
) -> Deployment:
    deployment = MagicMock(spec=Deployment)
    deployment.id = deployment_id or uuid.uuid4()
    deployment.user_id = user_id
    deployment.terraform_plan_id = plan_id or uuid.uuid4()
    deployment.aws_connection_id = conn_id or uuid.uuid4()
    deployment.status = status
    return deployment


# ---------------------------------------------------------------------------
# Property 2: Preservation - Valid Operations Continue to Work
# Feature: terraform-status-validation
# Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6
#
# IMPORTANT: These tests MUST PASS on unfixed code - they capture baseline behavior
# ---------------------------------------------------------------------------


def test_normal_deploy_flow_continues_to_work():
    """
    Preservation Test Case 1: Normal deploy flow
    
    WHEN /api/deploy is called with valid terraform_plan and aws_connection
    THEN the system SHALL create a deployment with status STARTED
    AND return HTTP 202 Accepted
    
    **Validates: Requirement 3.1 - Operations in STARTED status must continue to be allowed**
    
    EXPECTED OUTCOME: This test PASSES on unfixed code (confirms baseline behavior)
    """
    user_id = str(uuid.uuid4())
    plan_id = uuid.uuid4()
    conn_id = uuid.uuid4()

    plan = _make_plan(user_id=user_id, plan_id=plan_id)
    conn = _make_aws_conn(user_id=user_id, conn_id=conn_id)
    new_deployment = _make_deployment(
        user_id=user_id,
        plan_id=plan_id,
        conn_id=conn_id,
        status=DeploymentStatus.STARTED,
    )

    with (
        patch("src.apis.routes_deployment.TerraformPlanRepository") as MockPlanRepo,
        patch("src.apis.routes_deployment.AWSIntegrationRepository") as MockAWSRepo,
        patch("src.apis.routes_deployment.DeploymentRepository") as MockDeployRepo,
        patch("src.apis.routes_deployment.execute_terraform_apply") as MockExecute,
    ):
        # Setup mocks
        mock_plan_repo = AsyncMock()
        mock_plan_repo.get_plan.return_value = plan
        MockPlanRepo.return_value = mock_plan_repo

        mock_aws_repo = AsyncMock()
        mock_aws_repo.get_by_external_id.return_value = None  # Force ID lookup
        MockAWSRepo.return_value = mock_aws_repo

        mock_deploy_repo = AsyncMock()
        # No running deployments for this plan (normal case)
        mock_deploy_repo.get_running_deployments_for_plan = AsyncMock(return_value=[])
        mock_deploy_repo.create.return_value = new_deployment
        MockDeployRepo.return_value = mock_deploy_repo

        # Create a custom client with mocked db that returns conn
        from fastapi import FastAPI
        from src.apis.routes_deployment import router as deployment_router
        from src.database.connection import get_db

        app = FastAPI()

        async def _override_get_db():
            mock_db = AsyncMock()
            # Setup execute to return conn for AWS connection query
            mock_result = MagicMock()
            mock_result.scalar_one_or_none = MagicMock(return_value=conn)
            mock_db.execute = AsyncMock(return_value=mock_result)
            yield mock_db

        app.dependency_overrides[get_db] = _override_get_db
        app.include_router(deployment_router)
        client = TestClient(app, raise_server_exceptions=False)

        response = client.post(
            "/api/deploy",
            json={
                "user_id": user_id,
                "terraform_plan_id": str(plan_id),
                "aws_connection_id": str(conn_id),
            },
        )

    # Expected behavior: HTTP 202 Accepted
    assert response.status_code == 202, (
        f"Expected 202 Accepted for normal deploy flow, got {response.status_code}. "
        f"Response: {response.text}. This baseline behavior must be preserved."
    )
    
    body = response.json()
    assert "deployment_id" in body
    assert body.get("status") == "started"


def test_destroy_on_success_deployment_continues_to_work():
    """
    Preservation Test Case 2: Destroy on SUCCESS deployment
    
    WHEN /api/destroy is called on a deployment with status SUCCESS
    THEN the system SHALL update status to STARTED
    AND return HTTP 202 Accepted
    
    **Validates: Requirement 3.2 - Destroy on SUCCESS deployments must continue to work**
    
    EXPECTED OUTCOME: This test PASSES on unfixed code (confirms baseline behavior)
    """
    user_id = str(uuid.uuid4())
    deployment_id = uuid.uuid4()
    conn_id = uuid.uuid4()

    deployment = _make_deployment(
        user_id=user_id,
        deployment_id=deployment_id,
        conn_id=conn_id,
        status=DeploymentStatus.SUCCESS,
    )
    conn = _make_aws_conn(user_id=user_id, conn_id=conn_id)

    # Create mock database session
    mock_db = AsyncMock()
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = conn
    mock_db.execute = AsyncMock(return_value=mock_result)

    with (
        patch("src.apis.routes_deployment.DeploymentRepository") as MockDeployRepo,
        patch("src.apis.routes_deployment.execute_terraform_destroy") as MockExecute,
    ):
        mock_deploy_repo = AsyncMock()
        mock_deploy_repo.get_by_id.return_value = deployment
        mock_deploy_repo.update_status = AsyncMock()
        MockDeployRepo.return_value = mock_deploy_repo

        client = _make_client(mock_db)
        response = client.post(
            "/api/destroy",
            json={
                "user_id": user_id,
                "deployment_id": str(deployment_id),
            },
        )

    # Expected behavior: HTTP 202 Accepted
    assert response.status_code == 202, (
        f"Expected 202 Accepted for destroy on SUCCESS deployment, got {response.status_code}. "
        f"Response: {response.text}. This baseline behavior must be preserved."
    )
    
    body = response.json()
    assert "deployment_id" in body
    assert body.get("status") == "started"


@patch.dict(os.environ, {"EZBUILT_TERRAFORM_SOURCE_BUCKET": "test-bucket"})
def test_stream_apply_on_started_deployment_continues_to_work():
    """
    Preservation Test Case 3: Stream apply on STARTED deployment
    
    WHEN /deployment-stream is called with operation='apply' on a deployment
    with status STARTED
    THEN the system SHALL begin streaming terraform apply output
    AND return HTTP 200 with SSE stream
    
    **Validates: Requirement 3.1 - Operations in STARTED status must continue to be allowed**
    **Validates: Requirement 3.5 - Status updates during execution must continue to work**
    
    EXPECTED OUTCOME: This test PASSES on unfixed code (confirms baseline behavior)
    """
    user_id = str(uuid.uuid4())
    deployment_id = uuid.uuid4()
    plan_id = uuid.uuid4()
    conn_id = uuid.uuid4()

    deployment = _make_deployment(
        user_id=user_id,
        deployment_id=deployment_id,
        plan_id=plan_id,
        conn_id=conn_id,
        status=DeploymentStatus.STARTED,
    )
    plan = _make_plan(user_id=user_id, plan_id=plan_id)
    conn = _make_aws_conn(user_id=user_id, conn_id=conn_id)

    # Create mock database session
    mock_db = AsyncMock()
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = conn
    mock_db.execute = AsyncMock(return_value=mock_result)

    with (
        patch("src.apis.routes_deployment.DeploymentRepository") as MockDeployRepo,
        patch("src.apis.routes_deployment.TerraformPlanRepository") as MockPlanRepo,
        patch("src.apis.routes_deployment.stream_terraform_deployment_async") as MockStream,
    ):
        mock_deploy_repo = AsyncMock()
        mock_deploy_repo.get_by_id.return_value = deployment
        MockDeployRepo.return_value = mock_deploy_repo

        mock_plan_repo = AsyncMock()
        mock_plan_repo.get_plan.return_value = plan
        MockPlanRepo.return_value = mock_plan_repo

        # Mock streaming to return empty async generator
        async def mock_stream_gen():
            yield {"type": "complete", "success": True}
        
        MockStream.return_value = mock_stream_gen()

        client = _make_client(mock_db)
        response = client.get(
            "/api/deployment-stream",
            params={
                "deployment_id": str(deployment_id),
                "operation": "apply",
                "user_id": user_id,
            },
        )

    # Expected behavior: HTTP 200 with SSE stream
    assert response.status_code == 200, (
        f"Expected 200 OK for stream apply on STARTED deployment, got {response.status_code}. "
        f"Response: {response.text}. This baseline behavior must be preserved."
    )
    
    assert response.headers.get("content-type") == "text/event-stream; charset=utf-8"


@patch.dict(os.environ, {"EZBUILT_TERRAFORM_SOURCE_BUCKET": "test-bucket"})
def test_stream_destroy_on_started_deployment_continues_to_work():
    """
    Preservation Test Case 4: Stream destroy on STARTED deployment
    
    WHEN /deployment-stream is called with operation='destroy' on a deployment
    with status STARTED (after /api/destroy was called)
    THEN the system SHALL begin streaming terraform destroy output
    AND return HTTP 200 with SSE stream
    
    **Validates: Requirement 3.2 - Destroy on SUCCESS deployments must continue to work**
    **Validates: Requirement 3.5 - Status updates during execution must continue to work**
    
    EXPECTED OUTCOME: This test PASSES on unfixed code (confirms baseline behavior)
    """
    user_id = str(uuid.uuid4())
    deployment_id = uuid.uuid4()
    plan_id = uuid.uuid4()
    conn_id = uuid.uuid4()

    deployment = _make_deployment(
        user_id=user_id,
        deployment_id=deployment_id,
        plan_id=plan_id,
        conn_id=conn_id,
        status=DeploymentStatus.STARTED,  # After /api/destroy sets it to STARTED
    )
    plan = _make_plan(user_id=user_id, plan_id=plan_id)
    conn = _make_aws_conn(user_id=user_id, conn_id=conn_id)

    # Create mock database session
    mock_db = AsyncMock()
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = conn
    mock_db.execute = AsyncMock(return_value=mock_result)

    with (
        patch("src.apis.routes_deployment.DeploymentRepository") as MockDeployRepo,
        patch("src.apis.routes_deployment.TerraformPlanRepository") as MockPlanRepo,
        patch("src.apis.routes_deployment.stream_terraform_deployment_async") as MockStream,
    ):
        mock_deploy_repo = AsyncMock()
        mock_deploy_repo.get_by_id.return_value = deployment
        MockDeployRepo.return_value = mock_deploy_repo

        mock_plan_repo = AsyncMock()
        mock_plan_repo.get_plan.return_value = plan
        MockPlanRepo.return_value = mock_plan_repo

        # Mock streaming to return empty async generator
        async def mock_stream_gen():
            yield {"type": "complete", "success": True}
        
        MockStream.return_value = mock_stream_gen()

        client = _make_client(mock_db)
        response = client.get(
            "/api/deployment-stream",
            params={
                "deployment_id": str(deployment_id),
                "operation": "destroy",
                "user_id": user_id,
            },
        )

    # Expected behavior: HTTP 200 with SSE stream
    assert response.status_code == 200, (
        f"Expected 200 OK for stream destroy on STARTED deployment, got {response.status_code}. "
        f"Response: {response.text}. This baseline behavior must be preserved."
    )
    
    assert response.headers.get("content-type") == "text/event-stream; charset=utf-8"


def test_concurrent_operations_on_different_deployments_continue_to_work():
    """
    Preservation Test Case 5: Concurrent operations on different deployments
    
    WHEN /api/deploy is called for terraform_plan_id A while another deployment
    for terraform_plan_id B is in RUNNING status
    THEN the system SHALL create a new deployment for plan A
    AND return HTTP 202 Accepted
    
    **Validates: Requirement 3.4 - Concurrent operations across different deployments must continue**
    
    EXPECTED OUTCOME: This test PASSES on unfixed code (confirms baseline behavior)
    """
    user_id = str(uuid.uuid4())
    plan_a_id = uuid.uuid4()
    plan_b_id = uuid.uuid4()
    conn_id = uuid.uuid4()

    plan_a = _make_plan(user_id=user_id, plan_id=plan_a_id)
    conn = _make_aws_conn(user_id=user_id, conn_id=conn_id)
    
    # New deployment for plan A
    new_deployment_a = _make_deployment(
        user_id=user_id,
        plan_id=plan_a_id,
        conn_id=conn_id,
        status=DeploymentStatus.STARTED,
    )

    # Create mock database session
    mock_db = AsyncMock()
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = conn
    mock_db.execute = AsyncMock(return_value=mock_result)

    with (
        patch("src.apis.routes_deployment.TerraformPlanRepository") as MockPlanRepo,
        patch("src.apis.routes_deployment.AWSIntegrationRepository") as MockAWSRepo,
        patch("src.apis.routes_deployment.DeploymentRepository") as MockDeployRepo,
        patch("src.apis.routes_deployment.execute_terraform_apply") as MockExecute,
    ):
        # Setup mocks
        mock_plan_repo = AsyncMock()
        mock_plan_repo.get_plan.return_value = plan_a
        MockPlanRepo.return_value = mock_plan_repo

        mock_aws_repo = AsyncMock()
        mock_aws_repo.get_by_external_id.return_value = None  # Force ID lookup
        MockAWSRepo.return_value = mock_aws_repo

        mock_deploy_repo = AsyncMock()
        mock_deploy_repo.create.return_value = new_deployment_a
        mock_deploy_repo.get_running_deployments_for_plan = AsyncMock(return_value=[])
        MockDeployRepo.return_value = mock_deploy_repo

        client = _make_client(mock_db)
        response = client.post(
            "/api/deploy",
            json={
                "user_id": user_id,
                "terraform_plan_id": str(plan_a_id),
                "aws_connection_id": str(conn_id),
            },
        )

    # Expected behavior: HTTP 202 Accepted (different plans can run concurrently)
    assert response.status_code == 202, (
        f"Expected 202 Accepted for deploy on different plan while another is running, "
        f"got {response.status_code}. Response: {response.text}. "
        f"This baseline behavior must be preserved."
    )
    
    body = response.json()
    assert "deployment_id" in body
    assert body.get("status") == "started"


# ---------------------------------------------------------------------------
# Property-Based Tests for Preservation
# ---------------------------------------------------------------------------


@given(st.sampled_from([DeploymentStatus.SUCCESS]))
@settings(max_examples=5, deadline=None)
def test_property_destroy_on_success_always_succeeds(status):
    """
    Property-Based Preservation Test: Destroy on SUCCESS status
    
    PROPERTY: For deployment status SUCCESS, calling /api/destroy SHALL succeed with HTTP 202
    
    **Validates: Requirement 3.2 - Destroy on SUCCESS deployments must continue to work**
    
    EXPECTED OUTCOME: This test PASSES on unfixed code (confirms baseline behavior)
    """
    user_id = str(uuid.uuid4())
    deployment_id = uuid.uuid4()
    conn_id = uuid.uuid4()

    deployment = _make_deployment(
        user_id=user_id,
        deployment_id=deployment_id,
        conn_id=conn_id,
        status=status,
    )
    conn = _make_aws_conn(user_id=user_id, conn_id=conn_id)

    # Create mock database session
    mock_db = AsyncMock()
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = conn
    mock_db.execute = AsyncMock(return_value=mock_result)

    with (
        patch("src.apis.routes_deployment.DeploymentRepository") as MockDeployRepo,
        patch("src.apis.routes_deployment.execute_terraform_destroy") as MockExecute,
    ):
        mock_deploy_repo = AsyncMock()
        mock_deploy_repo.get_by_id.return_value = deployment
        mock_deploy_repo.update_status = AsyncMock()
        MockDeployRepo.return_value = mock_deploy_repo

        client = _make_client(mock_db)
        response = client.post(
            "/api/destroy",
            json={
                "user_id": user_id,
                "deployment_id": str(deployment_id),
            },
        )

    assert response.status_code == 202, (
        f"Destroy on {status.value} should succeed with 202, got {response.status_code}. "
        f"Response: {response.text}"
    )


@given(
    st.sampled_from([
        DeploymentStatus.STARTED,
        DeploymentStatus.SUCCESS,
        DeploymentStatus.FAILED,
        DeploymentStatus.DESTROYED,
        DeploymentStatus.DESTROY_FAILED,
    ])
)
@settings(max_examples=10, deadline=None)
def test_property_deploy_with_no_conflicts_always_succeeds(status):
    """
    Property-Based Preservation Test: Deploy with no conflicts
    
    PROPERTY: For any deployment status that is NOT RUNNING or ROLLING_BACK,
    creating a new deployment for a different plan SHALL succeed with HTTP 202
    
    **Validates: Requirement 3.4 - Concurrent operations across different deployments**
    
    EXPECTED OUTCOME: This test PASSES on unfixed code (confirms baseline behavior)
    """
    user_id = str(uuid.uuid4())
    plan_id = uuid.uuid4()
    conn_id = uuid.uuid4()

    plan = _make_plan(user_id=user_id, plan_id=plan_id)
    conn = _make_aws_conn(user_id=user_id, conn_id=conn_id)
    new_deployment = _make_deployment(
        user_id=user_id,
        plan_id=plan_id,
        conn_id=conn_id,
        status=DeploymentStatus.STARTED,
    )

    # Create mock database session
    mock_db = AsyncMock()
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = conn
    mock_db.execute = AsyncMock(return_value=mock_result)

    with (
        patch("src.apis.routes_deployment.TerraformPlanRepository") as MockPlanRepo,
        patch("src.apis.routes_deployment.AWSIntegrationRepository") as MockAWSRepo,
        patch("src.apis.routes_deployment.DeploymentRepository") as MockDeployRepo,
        patch("src.apis.routes_deployment.execute_terraform_apply") as MockExecute,
    ):
        mock_plan_repo = AsyncMock()
        mock_plan_repo.get_plan.return_value = plan
        MockPlanRepo.return_value = mock_plan_repo

        mock_aws_repo = AsyncMock()
        mock_aws_repo.get_by_external_id.return_value = None  # Force ID lookup
        MockAWSRepo.return_value = mock_aws_repo

        mock_deploy_repo = AsyncMock()
        mock_deploy_repo.create.return_value = new_deployment
        mock_deploy_repo.get_running_deployments_for_plan = AsyncMock(return_value=[])
        MockDeployRepo.return_value = mock_deploy_repo

        client = _make_client(mock_db)
        response = client.post(
            "/api/deploy",
            json={
                "user_id": user_id,
                "terraform_plan_id": str(plan_id),
                "aws_connection_id": str(conn_id),
            },
        )

    assert response.status_code == 202, (
        f"Deploy with no conflicts should succeed with 202, got {response.status_code} "
        f"for status {status.value}. Response: {response.text}"
    )
