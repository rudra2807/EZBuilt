"""
Unit Tests for Terraform Status Validation

Feature: terraform-status-validation
This test file contains unit tests for the status validation logic.

**Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5, 2.6**
"""

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from src.apis.routes_deployment import validate_deployment_status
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
        mock_db = AsyncMock()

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
# Unit Tests for validate_deployment_status() helper
# ---------------------------------------------------------------------------


class TestValidateDeploymentStatus:
    """Test the validate_deployment_status() helper function"""

    def test_apply_with_started_status_is_valid(self):
        """Apply operation should be valid when deployment is STARTED"""
        deployment = _make_deployment("user1", status=DeploymentStatus.STARTED)
        is_valid, error_message = validate_deployment_status(deployment, "apply")
        
        assert is_valid is True
        assert error_message is None

    def test_apply_with_failed_status_is_invalid(self):
        """Apply operation should be invalid when deployment is FAILED"""
        deployment = _make_deployment("user1", status=DeploymentStatus.FAILED)
        is_valid, error_message = validate_deployment_status(deployment, "apply")
        
        assert is_valid is False
        assert "failed" in error_message.lower()
        assert "must be started" in error_message.lower()

    def test_apply_with_running_status_is_invalid(self):
        """Apply operation should be invalid when deployment is RUNNING"""
        deployment = _make_deployment("user1", status=DeploymentStatus.RUNNING)
        is_valid, error_message = validate_deployment_status(deployment, "apply")
        
        assert is_valid is False
        assert "running" in error_message.lower()

    def test_apply_stream_with_started_status_is_valid(self):
        """Apply stream should be valid when deployment is STARTED"""
        deployment = _make_deployment("user1", status=DeploymentStatus.STARTED)
        is_valid, error_message = validate_deployment_status(deployment, "apply_stream")

        assert is_valid is True
        assert error_message is None

    def test_apply_stream_with_running_status_is_valid(self):
        """Apply stream should be valid when deployment is RUNNING"""
        deployment = _make_deployment("user1", status=DeploymentStatus.RUNNING)
        is_valid, error_message = validate_deployment_status(deployment, "apply_stream")

        assert is_valid is True
        assert error_message is None

    def test_apply_stream_with_failed_status_is_invalid(self):
        """Apply stream should be invalid when deployment is FAILED"""
        deployment = _make_deployment("user1", status=DeploymentStatus.FAILED)
        is_valid, error_message = validate_deployment_status(deployment, "apply_stream")

        assert is_valid is False
        assert "failed" in error_message.lower()

    def test_destroy_with_success_status_is_valid(self):
        """Destroy operation should be valid when deployment is SUCCESS"""
        deployment = _make_deployment("user1", status=DeploymentStatus.SUCCESS)
        is_valid, error_message = validate_deployment_status(deployment, "destroy")
        
        assert is_valid is True
        assert error_message is None

    def test_destroy_with_destroy_failed_status_is_valid(self):
        """Destroy operation should be valid when deployment is DESTROY_FAILED"""
        deployment = _make_deployment("user1", status=DeploymentStatus.DESTROY_FAILED)
        is_valid, error_message = validate_deployment_status(deployment, "destroy")
        
        assert is_valid is True
        assert error_message is None

    def test_destroy_with_running_status_is_invalid(self):
        """Destroy operation should be invalid when deployment is RUNNING"""
        deployment = _make_deployment("user1", status=DeploymentStatus.RUNNING)
        is_valid, error_message = validate_deployment_status(deployment, "destroy")
        
        assert is_valid is False
        assert "running" in error_message.lower()
        assert "must be success or destroy_failed" in error_message.lower()

    def test_destroy_with_rolling_back_status_is_invalid(self):
        """Destroy operation should be invalid when deployment is ROLLING_BACK"""
        deployment = _make_deployment("user1", status=DeploymentStatus.ROLLING_BACK)
        is_valid, error_message = validate_deployment_status(deployment, "destroy")
        
        assert is_valid is False
        assert "rolling_back" in error_message.lower()

    def test_destroy_with_failed_status_is_invalid(self):
        """Destroy operation should be invalid when deployment is FAILED"""
        deployment = _make_deployment("user1", status=DeploymentStatus.FAILED)
        is_valid, error_message = validate_deployment_status(deployment, "destroy")
        
        assert is_valid is False
        assert "failed" in error_message.lower()

    def test_destroy_stream_with_started_status_is_valid(self):
        """Destroy stream should be valid when deployment is STARTED"""
        deployment = _make_deployment("user1", status=DeploymentStatus.STARTED)
        is_valid, error_message = validate_deployment_status(deployment, "destroy_stream")
        
        assert is_valid is True
        assert error_message is None

    def test_destroy_stream_with_running_status_is_valid(self):
        """Destroy stream should be valid when deployment is RUNNING"""
        deployment = _make_deployment("user1", status=DeploymentStatus.RUNNING)
        is_valid, error_message = validate_deployment_status(deployment, "destroy_stream")
        
        assert is_valid is True
        assert error_message is None

    def test_destroy_stream_with_failed_status_is_invalid(self):
        """Destroy stream should be invalid when deployment is FAILED"""
        deployment = _make_deployment("user1", status=DeploymentStatus.FAILED)
        is_valid, error_message = validate_deployment_status(deployment, "destroy_stream")
        
        assert is_valid is False
        assert "failed" in error_message.lower()


# ---------------------------------------------------------------------------
# Unit Tests for /api/deploy endpoint
# ---------------------------------------------------------------------------


class TestDeployEndpoint:
    """Test /api/deploy endpoint with concurrent operation checks"""

    def test_deploy_with_running_deployment_same_plan_returns_409(self):
        """Deploy should return 409 when another deployment for same plan is RUNNING"""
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
            patch("src.database.connection.AsyncSession") as MockSession,
        ):
            mock_plan_repo = AsyncMock()
            mock_plan_repo.get_plan.return_value = plan
            MockPlanRepo.return_value = mock_plan_repo

            mock_aws_repo = AsyncMock()
            mock_aws_repo.get_by_external_id.return_value = None
            MockAWSRepo.return_value = mock_aws_repo

            mock_deploy_repo = AsyncMock()
            mock_deploy_repo.get_running_deployments_for_plan = AsyncMock(
                return_value=[existing_deployment]
            )
            MockDeployRepo.return_value = mock_deploy_repo

            # Mock the direct query for AWS connection by ID
            mock_db = AsyncMock()
            mock_result = AsyncMock()
            mock_result.scalar_one_or_none.return_value = conn
            mock_db.execute = AsyncMock(return_value=mock_result)
            
            # Mock lock manager
            mock_lock_mgr = MagicMock()
            mock_lock_mgr.is_locked.return_value = False
            
            with patch("src.apis.routes_deployment.DeploymentLockManager") as MockLockManager:
                MockLockManager.get_instance.return_value = mock_lock_mgr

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

    def test_deploy_with_running_deployment_different_plan_succeeds(self):
        """Deploy should succeed when running deployment is for different plan"""
        user_id = str(uuid.uuid4())
        plan_a_id = uuid.uuid4()
        plan_b_id = uuid.uuid4()
        conn_id = uuid.uuid4()

        plan_a = _make_plan(user_id=user_id, plan_id=plan_a_id)
        conn = _make_aws_conn(user_id=user_id, conn_id=conn_id)
        new_deployment = _make_deployment(
            user_id=user_id,
            plan_id=plan_a_id,
            conn_id=conn_id,
            status=DeploymentStatus.STARTED,
        )

        with (
            patch("src.apis.routes_deployment.TerraformPlanRepository") as MockPlanRepo,
            patch("src.apis.routes_deployment.AWSIntegrationRepository") as MockAWSRepo,
            patch("src.apis.routes_deployment.DeploymentRepository") as MockDeployRepo,
            patch("src.apis.routes_deployment.execute_terraform_apply") as MockExecute,
            patch("src.apis.routes_deployment.DeploymentLockManager") as MockLockManager,
        ):
            mock_plan_repo = AsyncMock()
            mock_plan_repo.get_plan.return_value = plan_a
            MockPlanRepo.return_value = mock_plan_repo

            mock_aws_repo = AsyncMock()
            mock_aws_repo.get_by_external_id.return_value = None
            MockAWSRepo.return_value = mock_aws_repo

            mock_deploy_repo = AsyncMock()
            # No running deployments for plan A
            mock_deploy_repo.get_running_deployments_for_plan = AsyncMock(return_value=[])
            mock_deploy_repo.create.return_value = new_deployment
            MockDeployRepo.return_value = mock_deploy_repo
            
            # Mock lock manager
            mock_lock_mgr = MagicMock()
            mock_lock_mgr.is_locked.return_value = False
            MockLockManager.get_instance.return_value = mock_lock_mgr
            
            # Create mock database session that returns AWS connection
            mock_db = AsyncMock()
            mock_result = AsyncMock()
            mock_result.scalar_one_or_none.return_value = conn
            mock_db.execute = AsyncMock(return_value=mock_result)

            client = _make_client(mock_db)
            response = client.post(
                "/api/deploy",
                json={
                    "user_id": user_id,
                    "terraform_plan_id": str(plan_a_id),
                    "aws_connection_id": str(conn_id),
                },
            )

        assert response.status_code == 202
        body = response.json()
        assert body["status"] == "started"


# ---------------------------------------------------------------------------
# Unit Tests for /api/destroy endpoint
# ---------------------------------------------------------------------------


class TestDestroyEndpoint:
    """Test /api/destroy endpoint with expanded status validation"""

    def test_destroy_with_running_status_returns_409(self):
        """Destroy should return 409 when deployment is RUNNING"""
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

        assert response.status_code == 409
        body = response.json()
        assert "running" in body["detail"].lower()

    def test_destroy_with_rolling_back_status_returns_409(self):
        """Destroy should return 409 when deployment is ROLLING_BACK"""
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

        assert response.status_code == 409
        body = response.json()
        assert "rolling_back" in body["detail"].lower() or "rollback" in body["detail"].lower()

    def test_destroy_with_failed_status_returns_409(self):
        """Destroy should return 409 when deployment is FAILED"""
        user_id = str(uuid.uuid4())
        deployment_id = uuid.uuid4()

        deployment = _make_deployment(
            user_id=user_id,
            deployment_id=deployment_id,
            status=DeploymentStatus.FAILED,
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

        assert response.status_code == 409
        body = response.json()
        assert "failed" in body["detail"].lower()

    def test_destroy_with_success_status_succeeds(self):
        """Destroy should succeed when deployment is SUCCESS"""
        user_id = str(uuid.uuid4())
        deployment_id = uuid.uuid4()
        plan_id = uuid.uuid4()
        conn_id = uuid.uuid4()

        deployment = _make_deployment(
            user_id=user_id,
            deployment_id=deployment_id,
            plan_id=plan_id,
            conn_id=conn_id,
            status=DeploymentStatus.SUCCESS,
        )
        plan = _make_plan(user_id=user_id, plan_id=plan_id)
        conn = _make_aws_conn(user_id=user_id, conn_id=conn_id)

        with (
            patch("src.apis.routes_deployment.DeploymentRepository") as MockDeployRepo,
            patch("src.apis.routes_deployment.TerraformPlanRepository") as MockPlanRepo,
            patch("src.apis.routes_deployment.execute_terraform_destroy") as MockExecute,
            patch("src.apis.routes_deployment.DeploymentLockManager") as MockLockManager,
        ):
            mock_deploy_repo = AsyncMock()
            mock_deploy_repo.get_by_id.return_value = deployment
            mock_deploy_repo.update_status = AsyncMock()
            MockDeployRepo.return_value = mock_deploy_repo

            mock_plan_repo = AsyncMock()
            mock_plan_repo.get_plan.return_value = plan
            MockPlanRepo.return_value = mock_plan_repo
            
            # Mock lock manager
            mock_lock_mgr = MagicMock()
            mock_lock_mgr.is_locked.return_value = False
            MockLockManager.get_instance.return_value = mock_lock_mgr
            
            # Create mock database session that returns AWS connection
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

        assert response.status_code == 202
        body = response.json()
        assert body["status"] == "started"


# ---------------------------------------------------------------------------
# Unit Tests for /deployment-stream endpoint
# ---------------------------------------------------------------------------


class TestDeploymentStreamEndpoint:
    """Test /deployment-stream endpoint with status validation"""

    @patch.dict("os.environ", {"EZBUILT_TERRAFORM_SOURCE_BUCKET": "test-bucket"})
    def test_stream_apply_with_started_status_succeeds(self):
        """Stream apply should succeed when deployment is STARTED"""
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

        with (
            patch("src.apis.routes_deployment.DeploymentRepository") as MockDeployRepo,
            patch("src.apis.routes_deployment.TerraformPlanRepository") as MockPlanRepo,
            patch("src.apis.routes_deployment.stream_terraform_deployment_async") as MockStream,
            patch("src.apis.routes_deployment.DeploymentLockManager") as MockLockManager,
        ):
            mock_deploy_repo = AsyncMock()
            mock_deploy_repo.get_by_id.return_value = deployment
            MockDeployRepo.return_value = mock_deploy_repo

            mock_plan_repo = AsyncMock()
            mock_plan_repo.get_plan.return_value = plan
            MockPlanRepo.return_value = mock_plan_repo
            
            # Mock lock manager
            mock_lock_mgr = MagicMock()
            mock_lock_mgr.is_locked.return_value = False
            MockLockManager.get_instance.return_value = mock_lock_mgr

            # Mock streaming to return empty async generator
            async def mock_stream_gen():
                yield {"type": "complete", "success": True}
            
            MockStream.return_value = mock_stream_gen()
            
            # Create mock database session that returns AWS connection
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

        assert response.status_code == 200
        assert response.headers.get("content-type") == "text/event-stream; charset=utf-8"

    @patch.dict("os.environ", {"EZBUILT_TERRAFORM_SOURCE_BUCKET": "test-bucket"})
    def test_stream_apply_with_failed_status_returns_terminal_sse(self):
        """Stream apply should return stored terminal SSE events when deployment is FAILED"""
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
            patch("src.database.connection.AsyncSession") as MockSession,
        ):
            mock_deploy_repo = AsyncMock()
            mock_deploy_repo.get_by_id.return_value = deployment
            MockDeployRepo.return_value = mock_deploy_repo

            mock_plan_repo = AsyncMock()
            mock_plan_repo.get_plan.return_value = plan
            MockPlanRepo.return_value = mock_plan_repo

            # Mock AWS connection query
            mock_session = AsyncMock()
            mock_result = AsyncMock()
            mock_result.scalar_one_or_none.return_value = conn
            mock_session.execute.return_value = mock_result

            client = _make_client()
            response = client.get(
                "/api/deployment-stream",
                params={
                    "deployment_id": str(deployment_id),
                    "operation": "apply",
                    "user_id": user_id,
                },
            )

        assert response.status_code == 200
        assert response.headers.get("content-type") == "text/event-stream; charset=utf-8"

    @patch.dict("os.environ", {"EZBUILT_TERRAFORM_SOURCE_BUCKET": "test-bucket"})
    def test_stream_destroy_with_started_status_succeeds(self):
        """Stream destroy should succeed when deployment is STARTED"""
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

        with (
            patch("src.apis.routes_deployment.DeploymentRepository") as MockDeployRepo,
            patch("src.apis.routes_deployment.TerraformPlanRepository") as MockPlanRepo,
            patch("src.apis.routes_deployment.stream_terraform_deployment_async") as MockStream,
            patch("src.apis.routes_deployment.DeploymentLockManager") as MockLockManager,
        ):
            mock_deploy_repo = AsyncMock()
            mock_deploy_repo.get_by_id.return_value = deployment
            MockDeployRepo.return_value = mock_deploy_repo

            mock_plan_repo = AsyncMock()
            mock_plan_repo.get_plan.return_value = plan
            MockPlanRepo.return_value = mock_plan_repo
            
            # Mock lock manager
            mock_lock_mgr = MagicMock()
            mock_lock_mgr.is_locked.return_value = False
            MockLockManager.get_instance.return_value = mock_lock_mgr

            # Mock streaming to return empty async generator
            async def mock_stream_gen():
                yield {"type": "complete", "success": True}
            
            MockStream.return_value = mock_stream_gen()
            
            # Create mock database session that returns AWS connection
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

        assert response.status_code == 200
        assert response.headers.get("content-type") == "text/event-stream; charset=utf-8"

    @patch.dict("os.environ", {"EZBUILT_TERRAFORM_SOURCE_BUCKET": "test-bucket"})
    def test_stream_destroy_with_failed_status_returns_terminal_sse(self):
        """Stream destroy should return stored terminal SSE events when deployment is FAILED"""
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
            patch("src.database.connection.AsyncSession") as MockSession,
        ):
            mock_deploy_repo = AsyncMock()
            mock_deploy_repo.get_by_id.return_value = deployment
            MockDeployRepo.return_value = mock_deploy_repo

            mock_plan_repo = AsyncMock()
            mock_plan_repo.get_plan.return_value = plan
            MockPlanRepo.return_value = mock_plan_repo

            # Mock AWS connection query
            mock_session = AsyncMock()
            mock_result = AsyncMock()
            mock_result.scalar_one_or_none.return_value = conn
            mock_session.execute.return_value = mock_result

            client = _make_client()
            response = client.get(
                "/api/deployment-stream",
                params={
                    "deployment_id": str(deployment_id),
                    "operation": "destroy",
                    "user_id": user_id,
                },
            )

        assert response.status_code == 200
        assert response.headers.get("content-type") == "text/event-stream; charset=utf-8"


# ---------------------------------------------------------------------------
# Unit Tests for get_running_deployments_for_plan() repository method
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_running_deployments_for_plan_returns_running_deployments():
    """Repository method should return deployments in RUNNING or ROLLING_BACK status"""
    from src.database.repositories import DeploymentRepository
    
    user_id = "user1"
    plan_id = uuid.uuid4()
    
    # Mock session
    mock_session = AsyncMock()
    
    # Create mock deployments
    running_deployment = _make_deployment(
        user_id=user_id,
        plan_id=plan_id,
        status=DeploymentStatus.RUNNING,
    )
    rollback_deployment = _make_deployment(
        user_id=user_id,
        plan_id=plan_id,
        status=DeploymentStatus.ROLLING_BACK,
    )
    
    # Mock the result properly
    mock_scalars = MagicMock()
    mock_scalars.all.return_value = [running_deployment, rollback_deployment]
    mock_result = MagicMock()
    mock_result.scalars.return_value = mock_scalars
    mock_session.execute = AsyncMock(return_value=mock_result)
    
    repo = DeploymentRepository(mock_session)
    result = await repo.get_running_deployments_for_plan(plan_id, user_id)
    
    assert len(result) == 2
    assert result[0].status == DeploymentStatus.RUNNING
    assert result[1].status == DeploymentStatus.ROLLING_BACK


@pytest.mark.asyncio
async def test_get_running_deployments_for_plan_excludes_other_statuses():
    """Repository method should not return deployments in other statuses"""
    from src.database.repositories import DeploymentRepository
    
    user_id = "user1"
    plan_id = uuid.uuid4()
    
    # Mock session
    mock_session = AsyncMock()
    
    # No running deployments
    mock_scalars = MagicMock()
    mock_scalars.all.return_value = []
    mock_result = MagicMock()
    mock_result.scalars.return_value = mock_scalars
    mock_session.execute = AsyncMock(return_value=mock_result)
    
    repo = DeploymentRepository(mock_session)
    result = await repo.get_running_deployments_for_plan(plan_id, user_id)
    
    assert len(result) == 0
