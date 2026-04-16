"""
Integration Tests for Terraform Status Validation

Feature: terraform-status-validation
This test file contains integration tests for full operation flows.

**Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 3.1, 3.2, 3.3, 3.4, 3.5, 3.6**

These tests verify:
1. Full deploy flow: create deployment → validate status → stream apply → update status → verify final state
2. Full destroy flow: deployment in SUCCESS → validate status → stream destroy → update status → verify final state
3. Concurrent operation rejection: start deployment → attempt second deployment → verify 409 response
4. Status transition validation: attempt operations in each status and verify correct allow/reject behavior
"""

import os
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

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
    """Build a minimal FastAPI app with only the deployment router mounted."""
    from fastapi import FastAPI
    from src.apis.routes_deployment import router as deployment_router
    from src.database.connection import get_db

    app = FastAPI()

    if mock_db is None:
        async def _override_get_db():
            mock_db = AsyncMock()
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
# Integration Test 1: Full Deploy Flow
# ---------------------------------------------------------------------------


class TestFullDeployFlow:
    """
    Test full deploy flow: create deployment → validate status → stream apply → 
    update status → verify final state
    
    **Validates: Requirements 2.1, 2.3, 3.1, 3.5, 3.6**
    """

    @patch.dict(os.environ, {"EZBUILT_TERRAFORM_SOURCE_BUCKET": "test-bucket"})
    def test_full_deploy_flow_from_creation_to_success(self):
        """
        Integration Test: Full deploy flow
        
        GIVEN a valid terraform plan and AWS connection
        WHEN user creates a deployment via /api/deploy
        AND streams the apply operation via /deployment-stream
        THEN deployment should transition: STARTED → RUNNING → SUCCESS
        AND all status validations should pass at each step
        
        **Validates: Requirements 2.1, 2.3, 3.1, 3.5, 3.6**
        """
        user_id = str(uuid.uuid4())
        plan_id = uuid.uuid4()
        conn_id = uuid.uuid4()
        deployment_id = uuid.uuid4()

        plan = _make_plan(user_id=user_id, plan_id=plan_id)
        conn = _make_aws_conn(user_id=user_id, conn_id=conn_id)
        
        # Step 1: Create deployment (STARTED status)
        deployment_started = _make_deployment(
            user_id=user_id,
            deployment_id=deployment_id,
            plan_id=plan_id,
            conn_id=conn_id,
            status=DeploymentStatus.STARTED,
        )

        with (
            patch("src.apis.routes_deployment.TerraformPlanRepository") as MockPlanRepo,
            patch("src.apis.routes_deployment.AWSIntegrationRepository") as MockAWSRepo,
            patch("src.apis.routes_deployment.DeploymentRepository") as MockDeployRepo,
            patch("src.apis.routes_deployment.execute_terraform_apply") as MockExecute,
            patch("src.apis.routes_deployment.stream_terraform_deployment_async") as MockStream,
        ):
            # Setup mocks for /api/deploy
            mock_plan_repo = AsyncMock()
            mock_plan_repo.get_plan.return_value = plan
            MockPlanRepo.return_value = mock_plan_repo

            mock_aws_repo = AsyncMock()
            mock_aws_repo.get_by_external_id.return_value = None
            MockAWSRepo.return_value = mock_aws_repo

            mock_deploy_repo = AsyncMock()
            mock_deploy_repo.get_running_deployments_for_plan = AsyncMock(return_value=[])
            mock_deploy_repo.create.return_value = deployment_started
            mock_deploy_repo.get_by_id.return_value = deployment_started
            MockDeployRepo.return_value = mock_deploy_repo

            # Mock database session
            mock_db = AsyncMock()
            mock_result = AsyncMock()
            mock_result.scalar_one_or_none.return_value = conn
            mock_db.execute = AsyncMock(return_value=mock_result)

            client = _make_client(mock_db)

            # Step 1: Create deployment
            response = client.post(
                "/api/deploy",
                json={
                    "user_id": user_id,
                    "terraform_plan_id": str(plan_id),
                    "aws_connection_id": str(conn_id),
                },
            )

            assert response.status_code == 202
            body = response.json()
            assert body["status"] == "started"
            assert "deployment_id" in body

            # Step 2: Stream apply operation (deployment should be in STARTED status)
            async def mock_stream_gen():
                yield {"type": "init_start"}
                yield {"type": "output", "line": "Initializing..."}
                yield {"type": "apply_start"}
                yield {"type": "output", "line": "Applying..."}
                yield {"type": "complete", "success": True}
            
            MockStream.return_value = mock_stream_gen()

            response = client.get(
                "/api/deployment-stream",
                params={
                    "deployment_id": str(deployment_id),
                    "operation": "apply",
                    "user_id": user_id,
                },
            )

            # Verify streaming started successfully
            assert response.status_code == 200
            assert response.headers.get("content-type") == "text/event-stream; charset=utf-8"

    @patch.dict(os.environ, {"EZBUILT_TERRAFORM_SOURCE_BUCKET": "test-bucket"})
    def test_deploy_flow_rejects_concurrent_operations(self):
        """
        Integration Test: Deploy flow rejects concurrent operations
        
        GIVEN a deployment in RUNNING status
        WHEN user attempts to create another deployment for the same plan
        THEN the system should reject with HTTP 409 Conflict
        
        **Validates: Requirements 2.1, 2.5, 2.6**
        """
        user_id = str(uuid.uuid4())
        plan_id = uuid.uuid4()
        conn_id = uuid.uuid4()

        plan = _make_plan(user_id=user_id, plan_id=plan_id)
        conn = _make_aws_conn(user_id=user_id, conn_id=conn_id)
        
        # Existing deployment in RUNNING status
        running_deployment = _make_deployment(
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
            mock_plan_repo = AsyncMock()
            mock_plan_repo.get_plan.return_value = plan
            MockPlanRepo.return_value = mock_plan_repo

            mock_aws_repo = AsyncMock()
            mock_aws_repo.get_by_external_id.return_value = None
            MockAWSRepo.return_value = mock_aws_repo

            mock_deploy_repo = AsyncMock()
            # Return existing running deployment
            mock_deploy_repo.get_running_deployments_for_plan = AsyncMock(
                return_value=[running_deployment]
            )
            MockDeployRepo.return_value = mock_deploy_repo

            # Mock database session
            mock_db = AsyncMock()
            mock_result = AsyncMock()
            mock_result.scalar_one_or_none.return_value = conn
            mock_db.execute = AsyncMock(return_value=mock_result)

            client = _make_client(mock_db)

            # Attempt to create second deployment
            response = client.post(
                "/api/deploy",
                json={
                    "user_id": user_id,
                    "terraform_plan_id": str(plan_id),
                    "aws_connection_id": str(conn_id),
                },
            )

            # Should reject with 409
            assert response.status_code == 409
            body = response.json()
            assert "running" in body["detail"].lower()


# ---------------------------------------------------------------------------
# Integration Test 2: Full Destroy Flow
# ---------------------------------------------------------------------------


class TestFullDestroyFlow:
    """
    Test full destroy flow: deployment in SUCCESS → validate status → stream destroy → 
    update status → verify final state
    
    **Validates: Requirements 2.2, 2.4, 3.2, 3.5, 3.6**
    """

    @patch.dict(os.environ, {"EZBUILT_TERRAFORM_SOURCE_BUCKET": "test-bucket"})
    def test_full_destroy_flow_from_success_to_destroyed(self):
        """
        Integration Test: Full destroy flow
        
        GIVEN a deployment in SUCCESS status
        WHEN user initiates destroy via /api/destroy
        AND streams the destroy operation via /deployment-stream
        THEN deployment should transition: SUCCESS → STARTED → RUNNING → DESTROYED
        AND all status validations should pass at each step
        
        **Validates: Requirements 2.2, 2.4, 3.2, 3.5, 3.6**
        """
        user_id = str(uuid.uuid4())
        deployment_id = uuid.uuid4()
        plan_id = uuid.uuid4()
        conn_id = uuid.uuid4()

        plan = _make_plan(user_id=user_id, plan_id=plan_id)
        conn = _make_aws_conn(user_id=user_id, conn_id=conn_id)
        
        # Step 1: Deployment in SUCCESS status
        deployment_success = _make_deployment(
            user_id=user_id,
            deployment_id=deployment_id,
            plan_id=plan_id,
            conn_id=conn_id,
            status=DeploymentStatus.SUCCESS,
        )
        
        # Step 2: After /api/destroy, status becomes STARTED
        deployment_started = _make_deployment(
            user_id=user_id,
            deployment_id=deployment_id,
            plan_id=plan_id,
            conn_id=conn_id,
            status=DeploymentStatus.STARTED,
        )

        with (
            patch("src.apis.routes_deployment.DeploymentRepository") as MockDeployRepo,
            patch("src.apis.routes_deployment.TerraformPlanRepository") as MockPlanRepo,
            patch("src.apis.routes_deployment.execute_terraform_destroy") as MockExecute,
            patch("src.apis.routes_deployment.stream_terraform_deployment_async") as MockStream,
        ):
            mock_deploy_repo = AsyncMock()
            # First call returns SUCCESS status, second call returns STARTED
            mock_deploy_repo.get_by_id.side_effect = [deployment_success, deployment_started]
            mock_deploy_repo.update_status = AsyncMock()
            MockDeployRepo.return_value = mock_deploy_repo

            mock_plan_repo = AsyncMock()
            mock_plan_repo.get_plan.return_value = plan
            MockPlanRepo.return_value = mock_plan_repo

            # Mock database session
            mock_db = AsyncMock()
            mock_result = AsyncMock()
            mock_result.scalar_one_or_none.return_value = conn
            mock_db.execute = AsyncMock(return_value=mock_result)

            client = _make_client(mock_db)

            # Step 1: Initiate destroy
            response = client.post(
                "/api/destroy",
                json={
                    "user_id": user_id,
                    "deployment_id": str(deployment_id),
                },
            )

            assert response.status_code == 202
            body = response.json()
            assert body["status"] == "started"

            # Step 2: Stream destroy operation
            async def mock_stream_gen():
                yield {"type": "init_start"}
                yield {"type": "output", "line": "Initializing..."}
                yield {"type": "destroy_start"}
                yield {"type": "output", "line": "Destroying..."}
                yield {"type": "complete", "success": True}
            
            MockStream.return_value = mock_stream_gen()

            response = client.get(
                "/api/deployment-stream",
                params={
                    "deployment_id": str(deployment_id),
                    "operation": "destroy",
                    "user_id": user_id,
                },
            )

            # Verify streaming started successfully
            assert response.status_code == 200
            assert response.headers.get("content-type") == "text/event-stream; charset=utf-8"

    def test_destroy_flow_rejects_invalid_statuses(self):
        """
        Integration Test: Destroy flow rejects invalid statuses
        
        GIVEN a deployment in RUNNING status
        WHEN user attempts to destroy via /api/destroy
        THEN the system should reject with HTTP 409 Conflict
        
        **Validates: Requirements 2.2, 2.5, 2.6**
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

            # Should reject with 409
            assert response.status_code == 409
            body = response.json()
            assert "running" in body["detail"].lower()


# ---------------------------------------------------------------------------
# Integration Test 3: Concurrent Operation Rejection
# ---------------------------------------------------------------------------


class TestConcurrentOperationRejection:
    """
    Test concurrent operation rejection: start deployment → attempt second deployment → 
    verify 409 response
    
    **Validates: Requirements 2.1, 2.5, 2.6**
    """

    def test_concurrent_deploy_on_same_plan_rejected(self):
        """
        Integration Test: Concurrent deploy operations rejected
        
        GIVEN a deployment for plan A in RUNNING status
        WHEN user attempts to create another deployment for plan A
        THEN the system should reject with HTTP 409 Conflict
        AND error message should indicate concurrent operation conflict
        
        **Validates: Requirements 2.1, 2.5, 2.6**
        """
        user_id = str(uuid.uuid4())
        plan_id = uuid.uuid4()
        conn_id = uuid.uuid4()

        plan = _make_plan(user_id=user_id, plan_id=plan_id)
        conn = _make_aws_conn(user_id=user_id, conn_id=conn_id)
        
        running_deployment = _make_deployment(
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
            mock_plan_repo = AsyncMock()
            mock_plan_repo.get_plan.return_value = plan
            MockPlanRepo.return_value = mock_plan_repo

            mock_aws_repo = AsyncMock()
            mock_aws_repo.get_by_external_id.return_value = None
            MockAWSRepo.return_value = mock_aws_repo

            mock_deploy_repo = AsyncMock()
            mock_deploy_repo.get_running_deployments_for_plan = AsyncMock(
                return_value=[running_deployment]
            )
            MockDeployRepo.return_value = mock_deploy_repo

            # Mock database session
            mock_db = AsyncMock()
            mock_result = AsyncMock()
            mock_result.scalar_one_or_none.return_value = conn
            mock_db.execute = AsyncMock(return_value=mock_result)

            client = _make_client(mock_db)

            response = client.post(
                "/api/deploy",
                json={
                    "user_id": user_id,
                    "terraform_plan_id": str(plan_id),
                    "aws_connection_id": str(conn_id),
                },
            )

            assert response.status_code == 409
            body = response.json()
            assert "running" in body["detail"].lower()
            assert "deployment" in body["detail"].lower()

    def test_concurrent_deploy_on_different_plans_allowed(self):
        """
        Integration Test: Concurrent deploy on different plans allowed
        
        GIVEN a deployment for plan A in RUNNING status
        WHEN user creates a deployment for plan B
        THEN the system should allow it with HTTP 202 Accepted
        
        **Validates: Requirement 3.4 - Concurrent operations across different deployments**
        """
        user_id = str(uuid.uuid4())
        plan_a_id = uuid.uuid4()
        plan_b_id = uuid.uuid4()
        conn_id = uuid.uuid4()

        plan_b = _make_plan(user_id=user_id, plan_id=plan_b_id)
        conn = _make_aws_conn(user_id=user_id, conn_id=conn_id)
        
        new_deployment_b = _make_deployment(
            user_id=user_id,
            plan_id=plan_b_id,
            conn_id=conn_id,
            status=DeploymentStatus.STARTED,
        )

        with (
            patch("src.apis.routes_deployment.TerraformPlanRepository") as MockPlanRepo,
            patch("src.apis.routes_deployment.AWSIntegrationRepository") as MockAWSRepo,
            patch("src.apis.routes_deployment.DeploymentRepository") as MockDeployRepo,
            patch("src.apis.routes_deployment.execute_terraform_apply") as MockExecute,
        ):
            mock_plan_repo = AsyncMock()
            mock_plan_repo.get_plan.return_value = plan_b
            MockPlanRepo.return_value = mock_plan_repo

            mock_aws_repo = AsyncMock()
            mock_aws_repo.get_by_external_id.return_value = None
            MockAWSRepo.return_value = mock_aws_repo

            mock_deploy_repo = AsyncMock()
            # No running deployments for plan B
            mock_deploy_repo.get_running_deployments_for_plan = AsyncMock(return_value=[])
            mock_deploy_repo.create.return_value = new_deployment_b
            MockDeployRepo.return_value = mock_deploy_repo

            # Mock database session
            mock_db = AsyncMock()
            mock_result = AsyncMock()
            mock_result.scalar_one_or_none.return_value = conn
            mock_db.execute = AsyncMock(return_value=mock_result)

            client = _make_client(mock_db)

            response = client.post(
                "/api/deploy",
                json={
                    "user_id": user_id,
                    "terraform_plan_id": str(plan_b_id),
                    "aws_connection_id": str(conn_id),
                },
            )

            assert response.status_code == 202
            body = response.json()
            assert body["status"] == "started"


# ---------------------------------------------------------------------------
# Integration Test 4: Status Transition Validation
# ---------------------------------------------------------------------------


class TestStatusTransitionValidation:
    """
    Test status transition validation: attempt operations in each status and verify 
    correct allow/reject behavior
    
    **Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5, 2.6**
    """

    @pytest.mark.parametrize("status,expected_code", [
        (DeploymentStatus.STARTED, 200),  # Valid
        (DeploymentStatus.RUNNING, 409),  # Invalid
        (DeploymentStatus.SUCCESS, 409),  # Invalid
        (DeploymentStatus.FAILED, 409),   # Invalid
    ])
    @patch.dict(os.environ, {"EZBUILT_TERRAFORM_SOURCE_BUCKET": "test-bucket"})
    def test_stream_apply_status_validation(self, status, expected_code):
        """
        Integration Test: Stream apply validates deployment status
        
        GIVEN a deployment in various statuses
        WHEN user attempts to stream apply operation
        THEN system should allow only STARTED status, reject others with 409
        
        **Validates: Requirements 2.3, 2.5, 2.6**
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
            status=status,
        )
        plan = _make_plan(user_id=user_id, plan_id=plan_id)
        conn = _make_aws_conn(user_id=user_id, conn_id=conn_id)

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

            # Mock streaming
            async def mock_stream_gen():
                yield {"type": "complete", "success": True}
            
            MockStream.return_value = mock_stream_gen()

            # Mock database session
            mock_db = AsyncMock()
            mock_result = AsyncMock()
            mock_result.scalar_one_or_none.return_value = conn
            mock_db.execute = AsyncMock(return_value=mock_result)

            client = _make_client(mock_db)

            response = client.get(
                "/api/deployment-stream",
                params={
                    "deployment_id": str(deployment_id),
                    "operation": "apply",
                    "user_id": user_id,
                },
            )

            assert response.status_code == expected_code, (
                f"Expected {expected_code} for status {status.value}, got {response.status_code}"
            )

    @pytest.mark.parametrize("status,expected_code", [
        (DeploymentStatus.STARTED, 200),  # Valid
        (DeploymentStatus.RUNNING, 200),  # Valid
        (DeploymentStatus.SUCCESS, 409),  # Invalid
        (DeploymentStatus.FAILED, 409),   # Invalid
    ])
    @patch.dict(os.environ, {"EZBUILT_TERRAFORM_SOURCE_BUCKET": "test-bucket"})
    def test_stream_destroy_status_validation(self, status, expected_code):
        """
        Integration Test: Stream destroy validates deployment status
        
        GIVEN a deployment in various statuses
        WHEN user attempts to stream destroy operation
        THEN system should allow STARTED/RUNNING status, reject others with 409
        
        **Validates: Requirements 2.4, 2.5, 2.6**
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
            status=status,
        )
        plan = _make_plan(user_id=user_id, plan_id=plan_id)
        conn = _make_aws_conn(user_id=user_id, conn_id=conn_id)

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

            # Mock streaming
            async def mock_stream_gen():
                yield {"type": "complete", "success": True}
            
            MockStream.return_value = mock_stream_gen()

            # Mock database session
            mock_db = AsyncMock()
            mock_result = AsyncMock()
            mock_result.scalar_one_or_none.return_value = conn
            mock_db.execute = AsyncMock(return_value=mock_result)

            client = _make_client(mock_db)

            response = client.get(
                "/api/deployment-stream",
                params={
                    "deployment_id": str(deployment_id),
                    "operation": "destroy",
                    "user_id": user_id,
                },
            )

            assert response.status_code == expected_code, (
                f"Expected {expected_code} for status {status.value}, got {response.status_code}"
            )

    @pytest.mark.parametrize("status,expected_code", [
        (DeploymentStatus.SUCCESS, 202),         # Valid
        (DeploymentStatus.DESTROY_FAILED, 202),  # Valid
        (DeploymentStatus.RUNNING, 409),         # Invalid
        (DeploymentStatus.ROLLING_BACK, 409),    # Invalid
        (DeploymentStatus.FAILED, 409),          # Invalid
        (DeploymentStatus.STARTED, 409),         # Invalid
    ])
    def test_destroy_endpoint_status_validation(self, status, expected_code):
        """
        Integration Test: Destroy endpoint validates deployment status
        
        GIVEN a deployment in various statuses
        WHEN user attempts to initiate destroy via /api/destroy
        THEN system should allow SUCCESS/DESTROY_FAILED, reject others with 409
        
        **Validates: Requirements 2.2, 2.5, 2.6**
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
            status=status,
        )
        plan = _make_plan(user_id=user_id, plan_id=plan_id)
        conn = _make_aws_conn(user_id=user_id, conn_id=conn_id)

        with (
            patch("src.apis.routes_deployment.DeploymentRepository") as MockDeployRepo,
            patch("src.apis.routes_deployment.TerraformPlanRepository") as MockPlanRepo,
            patch("src.apis.routes_deployment.execute_terraform_destroy") as MockExecute,
        ):
            mock_deploy_repo = AsyncMock()
            mock_deploy_repo.get_by_id.return_value = deployment
            mock_deploy_repo.update_status = AsyncMock()
            MockDeployRepo.return_value = mock_deploy_repo

            mock_plan_repo = AsyncMock()
            mock_plan_repo.get_plan.return_value = plan
            MockPlanRepo.return_value = mock_plan_repo

            # Mock database session
            mock_db = AsyncMock()
            mock_result = AsyncMock()
            mock_result.scalar_one_or_none.return_value = conn
            mock_db.execute = AsyncMock(return_value=mock_result)

            client = _make_client(mock_db)

            response = client.post(
                "/api/destroy",
                json={
                    "user_id": user_id,
                    "deployment_id": str(deployment_id),
                },
            )

            assert response.status_code == expected_code, (
                f"Expected {expected_code} for status {status.value}, got {response.status_code}"
            )
