import asyncio
import inspect
import json
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from src.database.connection import get_db
from src.database.models import (
    AWSIntegration,
    Deployment,
    DeploymentStatus,
    IntegrationStatus,
    TerraformPlan,
)
from src.services import deployment_service


def _build_app(mock_db):
    from src.apis.routes_deployment import router as deployment_router
    from src.apis.routes_terraform import router as terraform_router

    app = FastAPI()

    async def _override_get_db():
        yield mock_db

    app.dependency_overrides[get_db] = _override_get_db
    app.include_router(deployment_router)
    app.include_router(terraform_router)
    return app


def _make_plan(user_id: str, plan_id=None) -> TerraformPlan:
    plan = MagicMock(spec=TerraformPlan)
    plan.id = plan_id or uuid.uuid4()
    plan.user_id = user_id
    plan.s3_prefix = "some/prefix/"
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
    deployment.output = None
    deployment.error_message = None
    deployment.created_at = datetime.now(timezone.utc)
    deployment.updated_at = datetime.now(timezone.utc)
    deployment.completed_at = None
    return deployment


def _make_history_plan(user_id: str, plan_id: uuid.UUID, deployments: list[Deployment]):
    plan = MagicMock()
    plan.id = plan_id
    plan.user_id = user_id
    plan.original_requirements = "Create a test stack"
    plan.created_at = datetime.now(timezone.utc)
    plan.deployments = deployments
    return plan


def test_execution_services_use_detached_db_sessions():
    apply_sig = inspect.signature(deployment_service.execute_terraform_apply)
    destroy_sig = inspect.signature(deployment_service.execute_terraform_destroy)

    assert "db" not in apply_sig.parameters
    assert "db" not in destroy_sig.parameters

    source = inspect.getsource(deployment_service)
    assert "AsyncSessionLocal" in source
    assert "asyncio.to_thread" in source


@pytest.mark.asyncio
async def test_deploy_history_request_returns_while_task_is_running():
    user_id = str(uuid.uuid4())
    plan_id = uuid.uuid4()
    conn_id = uuid.uuid4()
    deployment_id = uuid.uuid4()

    plan = _make_plan(user_id=user_id, plan_id=plan_id)
    conn = _make_aws_conn(user_id=user_id, conn_id=conn_id)
    deployment = _make_deployment(
        user_id=user_id,
        deployment_id=deployment_id,
        plan_id=plan_id,
        conn_id=conn_id,
        status=DeploymentStatus.STARTED,
    )
    history_plan = _make_history_plan(user_id, plan_id, [deployment])

    mock_db = AsyncMock()
    aws_result = MagicMock()
    aws_result.scalar_one_or_none = MagicMock(return_value=conn)
    mock_db.execute = AsyncMock(return_value=aws_result)

    task_started = asyncio.Event()
    task_finished = asyncio.Event()

    async def _long_running():
        task_started.set()
        await asyncio.sleep(0.2)
        task_finished.set()

    def _launch_apply_task(**_kwargs):
        return asyncio.create_task(_long_running())

    with (
        patch("src.apis.routes_deployment.TerraformPlanRepository") as MockPlanRepo,
        patch("src.apis.routes_terraform.TerraformPlanRepository") as MockHistoryPlanRepo,
        patch("src.apis.routes_deployment.AWSIntegrationRepository") as MockAWSRepo,
        patch("src.apis.routes_deployment.DeploymentRepository") as MockDeployRepo,
        patch("src.apis.routes_deployment.launch_apply_task", side_effect=_launch_apply_task),
        patch("src.apis.routes_deployment.DeploymentLockManager") as MockLockManager,
    ):
        mock_plan_repo = AsyncMock()
        mock_plan_repo.get_plan.return_value = plan
        mock_plan_repo.get_user_plans_with_deployments.return_value = [history_plan]
        MockPlanRepo.return_value = mock_plan_repo
        MockHistoryPlanRepo.return_value = mock_plan_repo

        mock_aws_repo = AsyncMock()
        mock_aws_repo.get_by_external_id.return_value = None
        MockAWSRepo.return_value = mock_aws_repo

        mock_deploy_repo = AsyncMock()
        mock_deploy_repo.get_running_deployments_for_plan.return_value = []
        mock_deploy_repo.create.return_value = deployment
        MockDeployRepo.return_value = mock_deploy_repo

        mock_lock_mgr = MagicMock()
        mock_lock_mgr.is_locked.return_value = False
        MockLockManager.get_instance.return_value = mock_lock_mgr

        app = _build_app(mock_db)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            deploy_response = await client.post(
                "/api/deploy",
                json={
                    "user_id": user_id,
                    "terraform_plan_id": str(plan_id),
                    "aws_connection_id": str(conn_id),
                },
            )

            assert deploy_response.status_code == 202
            await asyncio.wait_for(task_started.wait(), timeout=1.0)

            history_response = await client.get(f"/api/user/{user_id}/history")
            assert history_response.status_code == 200
            assert history_response.json()["plans"][0]["id"] == str(plan_id)

            await asyncio.wait_for(task_finished.wait(), timeout=1.0)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("operation", "status", "launch_helper"),
    [
        ("apply", DeploymentStatus.STARTED, "launch_apply_task"),
        ("destroy", DeploymentStatus.STARTED, "launch_destroy_task"),
    ],
)
async def test_deployment_stream_returns_multiple_sse_chunks(operation, status, launch_helper):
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

    mock_db = AsyncMock()
    conn_result = MagicMock()
    conn_result.scalar_one_or_none = MagicMock(return_value=conn)
    mock_db.execute = AsyncMock(return_value=conn_result)

    async def _stream():
        yield {"type": "output", "line": "first line", "line_type": "default"}
        await asyncio.sleep(0.01)
        yield {"type": "output", "line": "second line", "line_type": "default"}
        await asyncio.sleep(0.01)
        yield {"type": "complete", "success": True}

    with (
        patch("src.apis.routes_deployment.DeploymentRepository") as MockDeployRepo,
        patch("src.apis.routes_deployment.TerraformPlanRepository") as MockPlanRepo,
        patch("src.apis.routes_deployment.stream_terraform_deployment_async", return_value=_stream()),
        patch(f"src.apis.routes_deployment.{launch_helper}") as MockLaunch,
        patch("src.apis.routes_deployment.DeploymentLockManager") as MockLockManager,
    ):
        mock_deploy_repo = AsyncMock()
        mock_deploy_repo.get_by_id.return_value = deployment
        MockDeployRepo.return_value = mock_deploy_repo

        mock_plan_repo = AsyncMock()
        mock_plan_repo.get_plan.return_value = plan
        MockPlanRepo.return_value = mock_plan_repo

        MockLaunch.return_value = asyncio.create_task(asyncio.sleep(0))

        mock_lock_mgr = MagicMock()
        mock_lock_mgr.is_locked.return_value = False
        MockLockManager.get_instance.return_value = mock_lock_mgr

        app = _build_app(mock_db)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get(
                "/api/deployment-stream",
                params={
                    "deployment_id": str(deployment_id),
                    "operation": operation,
                    "user_id": user_id,
                },
            )
            assert response.status_code == 200

        events = []
        for line in response.text.splitlines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
            if len(events) == 3:
                break

        assert [event["type"] for event in events] == ["output", "output", "complete"]


def test_deploy_route_schedules_apply_with_immutable_inputs_only():
    from fastapi.testclient import TestClient

    user_id = str(uuid.uuid4())
    plan_id = uuid.uuid4()
    conn_id = uuid.uuid4()
    deployment_id = uuid.uuid4()

    plan = _make_plan(user_id=user_id, plan_id=plan_id)
    conn = _make_aws_conn(user_id=user_id, conn_id=conn_id)
    deployment = _make_deployment(
        user_id=user_id,
        deployment_id=deployment_id,
        plan_id=plan_id,
        conn_id=conn_id,
    )

    mock_db = AsyncMock()
    aws_result = MagicMock()
    aws_result.scalar_one_or_none = MagicMock(return_value=conn)
    mock_db.execute = AsyncMock(return_value=aws_result)

    with (
        patch("src.apis.routes_deployment.TerraformPlanRepository") as MockPlanRepo,
        patch("src.apis.routes_deployment.AWSIntegrationRepository") as MockAWSRepo,
        patch("src.apis.routes_deployment.DeploymentRepository") as MockDeployRepo,
        patch("src.apis.routes_deployment.launch_apply_task") as MockLaunch,
        patch("src.apis.routes_deployment.DeploymentLockManager") as MockLockManager,
    ):
        mock_plan_repo = AsyncMock()
        mock_plan_repo.get_plan.return_value = plan
        MockPlanRepo.return_value = mock_plan_repo

        mock_aws_repo = AsyncMock()
        mock_aws_repo.get_by_external_id.return_value = None
        MockAWSRepo.return_value = mock_aws_repo

        mock_deploy_repo = AsyncMock()
        mock_deploy_repo.get_running_deployments_for_plan.return_value = []
        mock_deploy_repo.create.return_value = deployment
        MockDeployRepo.return_value = mock_deploy_repo

        mock_lock_mgr = MagicMock()
        mock_lock_mgr.is_locked.return_value = False
        MockLockManager.get_instance.return_value = mock_lock_mgr

        app = _build_app(mock_db)
        client = TestClient(app, raise_server_exceptions=False)

        response = client.post(
            "/api/deploy",
            json={
                "user_id": user_id,
                "terraform_plan_id": str(plan_id),
                "aws_connection_id": str(conn_id),
            },
        )

    assert response.status_code == 202
    MockLaunch.assert_called_once_with(
        deployment_id=deployment.id,
        terraform_plan_id=plan.id,
        s3_prefix=plan.s3_prefix,
        role_arn=conn.role_arn,
        external_id=conn.external_id,
    )


def test_destroy_route_schedules_destroy_with_immutable_inputs_only():
    from fastapi.testclient import TestClient

    user_id = str(uuid.uuid4())
    plan_id = uuid.uuid4()
    conn_id = uuid.uuid4()
    deployment_id = uuid.uuid4()

    plan = _make_plan(user_id=user_id, plan_id=plan_id)
    conn = _make_aws_conn(user_id=user_id, conn_id=conn_id)
    deployment = _make_deployment(
        user_id=user_id,
        deployment_id=deployment_id,
        plan_id=plan_id,
        conn_id=conn_id,
        status=DeploymentStatus.SUCCESS,
    )

    mock_db = AsyncMock()
    conn_result = MagicMock()
    conn_result.scalar_one_or_none = MagicMock(return_value=conn)
    mock_db.execute = AsyncMock(return_value=conn_result)

    with (
        patch("src.apis.routes_deployment.TerraformPlanRepository") as MockPlanRepo,
        patch("src.apis.routes_deployment.DeploymentRepository") as MockDeployRepo,
        patch("src.apis.routes_deployment.launch_destroy_task") as MockLaunch,
        patch("src.apis.routes_deployment.DeploymentLockManager") as MockLockManager,
    ):
        mock_plan_repo = AsyncMock()
        mock_plan_repo.get_plan.return_value = plan
        MockPlanRepo.return_value = mock_plan_repo

        mock_deploy_repo = AsyncMock()
        mock_deploy_repo.get_by_id.return_value = deployment
        mock_deploy_repo.update_status = AsyncMock()
        MockDeployRepo.return_value = mock_deploy_repo

        mock_lock_mgr = MagicMock()
        mock_lock_mgr.is_locked.return_value = False
        MockLockManager.get_instance.return_value = mock_lock_mgr

        app = _build_app(mock_db)
        client = TestClient(app, raise_server_exceptions=False)

        response = client.post(
            "/api/destroy",
            json={
                "user_id": user_id,
                "deployment_id": str(deployment_id),
            },
        )

    assert response.status_code == 202
    MockLaunch.assert_called_once_with(
        deployment_id=deployment.id,
        role_arn=conn.role_arn,
        external_id=conn.external_id,
        s3_prefix=plan.s3_prefix,
    )
