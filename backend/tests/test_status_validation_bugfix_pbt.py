"""
Property-Based Tests for Terraform Status Validation Bugfix

Feature: terraform-status-validation
This test file contains bug condition exploration tests that MUST FAIL on unfixed code.
Failure confirms the bug exists - these tests encode the expected behavior.
"""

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


def _make_client():
    """
    Build a minimal FastAPI app with only the deployment router mounted.
    """
    from fastapi import FastAPI
    from src.apis.routes_deployment import router as deployment_router
    from src.database.connection import get_db

    app = FastAPI()

    async def _override_get_db():
        mock_db = AsyncMock()
        # Setup execute to return a proper mock result
        mock_result = MagicMock()
        mock_result.scalar_one_or_none = MagicMock(return_value=None)
        mock_db.execute = AsyncMock(return_value=mock_result)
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
# Property 1: Bug Condition - Status Validation Prevents Invalid Operations
# Feature: terraform-status-validation
# Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5, 2.6
#
# CRITICAL: This test MUST FAIL on unfixed code - failure confirms the bug exists
# ---------------------------------------------------------------------------


def test_concurrent_deploy_should_return_409():
    """
    Bug Condition Test Case 1: Concurrent deploy operations
    
    WHEN /api/deploy is called with terraform_plan_id while another deployment
    for the same plan is in RUNNING status
    THEN the system SHALL reject with HTTP 409 Conflict
    AND error message SHALL indicate current status and reason for rejection
    
    **Validates: Requirements 2.1, 2.5, 2.6**
    
    EXPECTED OUTCOME: This test FAILS on unfixed code (proves bug exists)
    """
    user_id = str(uuid.uuid4())
    plan_id = uuid.uuid4()
    conn_id = uuid.uuid4()

    plan = _make_plan(user_id=user_id, plan_id=plan_id)
    conn = _make_aws_conn(user_id=user_id, conn_id=conn_id)
    
    # Existing deployment in RUNNING status for the same plan
    existing_deployment = _make_deployment(
        user_id=user_id,
        plan_id=plan_id,
        conn_id=conn_id,
        status=DeploymentStatus.RUNNING,
    )

    with (
        patch("src.apis.routes_deployment.TerraformPlanRepository") as MockPlanRepo,
        patch("src.apis.routes_deployment.AWSIntegrationRepository") as MockAWSRepo,
        patch("src.apis.routes_deployment.DeploymentRepository") as MockDeployRepo,
    ):
        # Setup mocks
        mock_plan_repo = AsyncMock()
        mock_plan_repo.get_plan.return_value = plan
        MockPlanRepo.return_value = mock_plan_repo

        mock_aws_repo = AsyncMock()
        mock_aws_repo.get_by_external_id.return_value = None
        MockAWSRepo.return_value = mock_aws_repo

        mock_deploy_repo = AsyncMock()
        # Simulate that there's a running deployment for this plan
        mock_deploy_repo.get_running_deployments_for_plan = AsyncMock(
            return_value=[existing_deployment]
        )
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

    # Expected behavior: HTTP 409 Conflict
    if response.status_code == 500:
        print(f"500 Error response text: {response.text}")
    assert response.status_code == 409, (
        f"Expected 409 Conflict when deploying with existing RUNNING deployment, "
        f"got {response.status_code}. This confirms the bug exists."
    )
    
    # Verify error message indicates status conflict
    body = response.json()
    detail = body.get("detail", "").lower()
    assert "running" in detail or "status" in detail, (
        "Error message should indicate current status and reason for rejection"
    )


def test_stream_apply_invalid_status_should_return_409():
    """
    Bug Condition Test Case 2: Stream apply with invalid status
    
    WHEN /deployment-stream is called with operation='apply' when deployment
    status is FAILED
    THEN the system SHALL reject with HTTP 409 Conflict
    AND error message SHALL indicate current status and reason for rejection
    
    **Validates: Requirements 2.3, 2.5, 2.6**
    
    EXPECTED OUTCOME: This test FAILS on unfixed code (proves bug exists)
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
        status=DeploymentStatus.FAILED,
    )
    plan = _make_plan(user_id=user_id, plan_id=plan_id)
    conn = _make_aws_conn(user_id=user_id, conn_id=conn_id)

    with (
        patch("src.apis.routes_deployment.DeploymentRepository") as MockDeployRepo,
        patch("src.apis.routes_deployment.TerraformPlanRepository") as MockPlanRepo,
        patch.dict("os.environ", {"EZBUILT_TERRAFORM_SOURCE_BUCKET": "test-bucket"}),
    ):
        mock_deploy_repo = AsyncMock()
        mock_deploy_repo.get_by_id.return_value = deployment
        MockDeployRepo.return_value = mock_deploy_repo

        mock_plan_repo = AsyncMock()
        mock_plan_repo.get_plan.return_value = plan
        MockPlanRepo.return_value = mock_plan_repo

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

        response = client.get(
            "/api/deployment-stream",
            params={
                "deployment_id": str(deployment_id),
                "operation": "apply",
                "user_id": user_id,
            },
        )

    # Expected behavior: HTTP 409 Conflict
    assert response.status_code == 409, (
        f"Expected 409 Conflict when streaming apply on FAILED deployment, "
        f"got {response.status_code}. This confirms the bug exists."
    )
    
    # Verify error message indicates status conflict
    body = response.json()
    detail = body.get("detail", "").lower()
    assert "failed" in detail or "status" in detail, (
        "Error message should indicate current status and reason for rejection"
    )


def test_destroy_during_running_should_return_409():
    """
    Bug Condition Test Case 3: Destroy during running deployment
    
    WHEN /api/destroy is called when deployment status is RUNNING
    THEN the system SHALL reject with HTTP 409 Conflict
    AND error message SHALL indicate current status and reason for rejection
    
    **Validates: Requirements 2.2, 2.5, 2.6**
    
    EXPECTED OUTCOME: This test FAILS on unfixed code (proves bug exists)
    """
    user_id = str(uuid.uuid4())
    deployment_id = uuid.uuid4()

    deployment = _make_deployment(
        user_id=user_id,
        deployment_id=deployment_id,
        status=DeploymentStatus.RUNNING,
    )

    with patch("src.apis.routes_deployment.DeploymentRepository") as MockDeployRepo:
        mock_deploy_repo = AsyncMock()
        mock_deploy_repo.get_by_id.return_value = deployment
        MockDeployRepo.return_value = mock_deploy_repo

        client = _make_client()
        response = client.post(
            "/api/destroy",
            json={
                "user_id": user_id,
                "deployment_id": str(deployment_id),
            },
        )

    # Expected behavior: HTTP 409 Conflict
    assert response.status_code == 409, (
        f"Expected 409 Conflict when destroying RUNNING deployment, "
        f"got {response.status_code}. This confirms the bug exists."
    )
    
    # Verify error message indicates status conflict
    body = response.json()
    detail = body.get("detail", "").lower()
    assert "running" in detail or "status" in detail, (
        "Error message should indicate current status and reason for rejection"
    )


def test_destroy_during_rollback_should_return_409():
    """
    Bug Condition Test Case 4: Destroy during rollback
    
    WHEN /api/destroy is called when deployment status is ROLLING_BACK
    THEN the system SHALL reject with HTTP 409 Conflict
    AND error message SHALL indicate current status and reason for rejection
    
    **Validates: Requirements 2.2, 2.5, 2.6**
    
    EXPECTED OUTCOME: This test FAILS on unfixed code (proves bug exists)
    """
    user_id = str(uuid.uuid4())
    deployment_id = uuid.uuid4()

    deployment = _make_deployment(
        user_id=user_id,
        deployment_id=deployment_id,
        status=DeploymentStatus.ROLLING_BACK,
    )

    with patch("src.apis.routes_deployment.DeploymentRepository") as MockDeployRepo:
        mock_deploy_repo = AsyncMock()
        mock_deploy_repo.get_by_id.return_value = deployment
        MockDeployRepo.return_value = mock_deploy_repo

        client = _make_client()
        response = client.post(
            "/api/destroy",
            json={
                "user_id": user_id,
                "deployment_id": str(deployment_id),
            },
        )

    # Expected behavior: HTTP 409 Conflict
    assert response.status_code == 409, (
        f"Expected 409 Conflict when destroying ROLLING_BACK deployment, "
        f"got {response.status_code}. This confirms the bug exists."
    )
    
    # Verify error message indicates status conflict
    body = response.json()
    detail = body.get("detail", "").lower()
    assert "rolling_back" in detail or "rollback" in detail or "status" in detail, (
        "Error message should indicate current status and reason for rejection"
    )


def test_stream_destroy_invalid_status_should_return_409():
    """
    Bug Condition Test Case 5: Stream destroy with invalid status
    
    WHEN /deployment-stream is called with operation='destroy' when deployment
    status is FAILED (not STARTED or RUNNING)
    THEN the system SHALL reject with HTTP 409 Conflict
    AND error message SHALL indicate current status and reason for rejection
    
    **Validates: Requirements 2.4, 2.5, 2.6**
    
    EXPECTED OUTCOME: This test FAILS on unfixed code (proves bug exists)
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
        status=DeploymentStatus.FAILED,
    )
    plan = _make_plan(user_id=user_id, plan_id=plan_id)
    conn = _make_aws_conn(user_id=user_id, conn_id=conn_id)

    with (
        patch("src.apis.routes_deployment.DeploymentRepository") as MockDeployRepo,
        patch("src.apis.routes_deployment.TerraformPlanRepository") as MockPlanRepo,
        patch.dict("os.environ", {"EZBUILT_TERRAFORM_SOURCE_BUCKET": "test-bucket"}),
    ):
        mock_deploy_repo = AsyncMock()
        mock_deploy_repo.get_by_id.return_value = deployment
        MockDeployRepo.return_value = mock_deploy_repo

        mock_plan_repo = AsyncMock()
        mock_plan_repo.get_plan.return_value = plan
        MockPlanRepo.return_value = mock_plan_repo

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

        response = client.get(
            "/api/deployment-stream",
            params={
                "deployment_id": str(deployment_id),
                "operation": "destroy",
                "user_id": user_id,
            },
        )

    # Expected behavior: HTTP 409 Conflict
    assert response.status_code == 409, (
        f"Expected 409 Conflict when streaming destroy on FAILED deployment, "
        f"got {response.status_code}. This confirms the bug exists."
    )
    
    # Verify error message indicates status conflict
    body = response.json()
    detail = body.get("detail", "").lower()
    assert "failed" in detail or "status" in detail, (
        "Error message should indicate current status and reason for rejection"
    )
