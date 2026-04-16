import asyncio
import json
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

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


def _build_app(mock_db):
    from src.apis.routes_deployment import router as deployment_router

    app = FastAPI()

    async def _override_get_db():
        yield mock_db

    app.dependency_overrides[get_db] = _override_get_db
    app.include_router(deployment_router)
    return app


def _make_plan(user_id: str, plan_id=None) -> TerraformPlan:
    plan = MagicMock(spec=TerraformPlan)
    plan.id = plan_id or uuid.uuid4()
    plan.user_id = user_id
    plan.s3_prefix = "plans/prefix"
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


def _mock_db_with_conn(conn):
    mock_db = AsyncMock()
    result = MagicMock()
    result.scalar_one_or_none = MagicMock(return_value=conn)
    mock_db.execute = AsyncMock(return_value=result)
    return mock_db


def _parse_sse_payloads(response_text: str) -> list[dict]:
    events = []
    for line in response_text.splitlines():
        if line.startswith("data: "):
            events.append(json.loads(line[6:]))
    return events


@pytest.mark.asyncio
async def test_deployment_stream_returns_400_for_invalid_operation():
    app = _build_app(AsyncMock())

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(
            "/api/deployment-stream",
            params={
                "deployment_id": str(uuid.uuid4()),
                "operation": "nonsense",
                "user_id": "user-1",
            },
        )

    assert response.status_code == 400
    assert "Operation must be 'apply' or 'destroy'" in response.json()["detail"]


@pytest.mark.asyncio
async def test_deployment_stream_returns_400_for_invalid_uuid():
    app = _build_app(AsyncMock())

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(
            "/api/deployment-stream",
            params={
                "deployment_id": "not-a-uuid",
                "operation": "apply",
                "user_id": "user-1",
            },
        )

    assert response.status_code == 400
    assert "Invalid deployment_id format" in response.json()["detail"]


@pytest.mark.asyncio
async def test_deployment_stream_returns_404_when_aws_connection_is_missing(monkeypatch):
    from src.apis import routes_deployment

    user_id = str(uuid.uuid4())
    deployment = _make_deployment(user_id=user_id, status=DeploymentStatus.STARTED)
    plan = _make_plan(user_id=user_id, plan_id=deployment.terraform_plan_id)
    mock_db = _mock_db_with_conn(None)

    mock_deploy_repo = AsyncMock()
    mock_deploy_repo.get_by_id.return_value = deployment
    mock_plan_repo = AsyncMock()
    mock_plan_repo.get_plan.return_value = plan

    monkeypatch.setattr(routes_deployment, "DeploymentRepository", lambda _db: mock_deploy_repo)
    monkeypatch.setattr(routes_deployment, "TerraformPlanRepository", lambda _db: mock_plan_repo)

    app = _build_app(mock_db)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(
            "/api/deployment-stream",
            params={
                "deployment_id": str(deployment.id),
                "operation": "apply",
                "user_id": user_id,
            },
        )

    assert response.status_code == 404
    assert response.json()["detail"] == "AWS connection not found for this deployment"


@pytest.mark.asyncio
async def test_deployment_stream_started_apply_launches_recovery_task(monkeypatch):
    from src.apis import routes_deployment

    user_id = str(uuid.uuid4())
    conn = _make_aws_conn(user_id=user_id)
    deployment = _make_deployment(
        user_id=user_id,
        plan_id=uuid.uuid4(),
        conn_id=conn.id,
        status=DeploymentStatus.STARTED,
    )
    plan = _make_plan(user_id=user_id, plan_id=deployment.terraform_plan_id)
    mock_db = _mock_db_with_conn(conn)

    mock_deploy_repo = AsyncMock()
    mock_deploy_repo.get_by_id.return_value = deployment
    mock_plan_repo = AsyncMock()
    mock_plan_repo.get_plan.return_value = plan
    launch_apply = MagicMock(return_value=asyncio.create_task(asyncio.sleep(0)))
    launch_destroy = MagicMock(return_value=asyncio.create_task(asyncio.sleep(0)))

    async def _stream():
        yield {"type": "complete", "success": True}

    lock_manager = MagicMock()
    lock_manager.is_locked.return_value = False

    monkeypatch.setattr(routes_deployment, "DeploymentRepository", lambda _db: mock_deploy_repo)
    monkeypatch.setattr(routes_deployment, "TerraformPlanRepository", lambda _db: mock_plan_repo)
    monkeypatch.setattr(routes_deployment, "launch_apply_task", launch_apply)
    monkeypatch.setattr(routes_deployment, "launch_destroy_task", launch_destroy)
    monkeypatch.setattr(routes_deployment, "stream_terraform_deployment_async", lambda **_kwargs: _stream())
    monkeypatch.setattr(routes_deployment.DeploymentLockManager, "get_instance", lambda: lock_manager)
    monkeypatch.setattr(routes_deployment.asyncio, "sleep", AsyncMock())

    app = _build_app(mock_db)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(
            "/api/deployment-stream",
            params={
                "deployment_id": str(deployment.id),
                "operation": "apply",
                "user_id": user_id,
            },
        )

    assert response.status_code == 200
    launch_apply.assert_called_once_with(
        deployment_id=deployment.id,
        terraform_plan_id=plan.id,
        s3_prefix=plan.s3_prefix,
        role_arn=conn.role_arn,
        external_id=conn.external_id,
    )
    launch_destroy.assert_not_called()


@pytest.mark.asyncio
async def test_deployment_stream_started_destroy_launches_recovery_task(monkeypatch):
    from src.apis import routes_deployment

    user_id = str(uuid.uuid4())
    conn = _make_aws_conn(user_id=user_id)
    deployment = _make_deployment(
        user_id=user_id,
        plan_id=uuid.uuid4(),
        conn_id=conn.id,
        status=DeploymentStatus.STARTED,
    )
    plan = _make_plan(user_id=user_id, plan_id=deployment.terraform_plan_id)
    mock_db = _mock_db_with_conn(conn)

    mock_deploy_repo = AsyncMock()
    mock_deploy_repo.get_by_id.return_value = deployment
    mock_plan_repo = AsyncMock()
    mock_plan_repo.get_plan.return_value = plan
    launch_apply = MagicMock(return_value=asyncio.create_task(asyncio.sleep(0)))
    launch_destroy = MagicMock(return_value=asyncio.create_task(asyncio.sleep(0)))

    async def _stream():
        yield {"type": "complete", "success": True}

    lock_manager = MagicMock()
    lock_manager.is_locked.return_value = False

    monkeypatch.setattr(routes_deployment, "DeploymentRepository", lambda _db: mock_deploy_repo)
    monkeypatch.setattr(routes_deployment, "TerraformPlanRepository", lambda _db: mock_plan_repo)
    monkeypatch.setattr(routes_deployment, "launch_apply_task", launch_apply)
    monkeypatch.setattr(routes_deployment, "launch_destroy_task", launch_destroy)
    monkeypatch.setattr(routes_deployment, "stream_terraform_deployment_async", lambda **_kwargs: _stream())
    monkeypatch.setattr(routes_deployment.DeploymentLockManager, "get_instance", lambda: lock_manager)
    monkeypatch.setattr(routes_deployment.asyncio, "sleep", AsyncMock())

    app = _build_app(mock_db)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(
            "/api/deployment-stream",
            params={
                "deployment_id": str(deployment.id),
                "operation": "destroy",
                "user_id": user_id,
            },
        )

    assert response.status_code == 200
    launch_destroy.assert_called_once_with(
        deployment_id=deployment.id,
        role_arn=conn.role_arn,
        external_id=conn.external_id,
        s3_prefix=plan.s3_prefix,
    )
    launch_apply.assert_not_called()


@pytest.mark.asyncio
async def test_deployment_stream_running_operation_does_not_relaunch(monkeypatch):
    from src.apis import routes_deployment

    user_id = str(uuid.uuid4())
    conn = _make_aws_conn(user_id=user_id)
    deployment = _make_deployment(
        user_id=user_id,
        plan_id=uuid.uuid4(),
        conn_id=conn.id,
        status=DeploymentStatus.RUNNING,
    )
    plan = _make_plan(user_id=user_id, plan_id=deployment.terraform_plan_id)
    mock_db = _mock_db_with_conn(conn)

    mock_deploy_repo = AsyncMock()
    mock_deploy_repo.get_by_id.return_value = deployment
    mock_plan_repo = AsyncMock()
    mock_plan_repo.get_plan.return_value = plan
    launch_apply = MagicMock()
    launch_destroy = MagicMock()

    async def _stream():
        yield {"type": "output", "line": "still running", "line_type": "default"}
        yield {"type": "complete", "success": True}

    lock_manager = MagicMock()
    lock_manager.is_locked.return_value = False

    monkeypatch.setattr(routes_deployment, "DeploymentRepository", lambda _db: mock_deploy_repo)
    monkeypatch.setattr(routes_deployment, "TerraformPlanRepository", lambda _db: mock_plan_repo)
    monkeypatch.setattr(routes_deployment, "launch_apply_task", launch_apply)
    monkeypatch.setattr(routes_deployment, "launch_destroy_task", launch_destroy)
    monkeypatch.setattr(routes_deployment, "stream_terraform_deployment_async", lambda **_kwargs: _stream())
    monkeypatch.setattr(routes_deployment.DeploymentLockManager, "get_instance", lambda: lock_manager)

    app = _build_app(mock_db)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(
            "/api/deployment-stream",
            params={
                "deployment_id": str(deployment.id),
                "operation": "destroy",
                "user_id": user_id,
            },
        )

    assert response.status_code == 200
    assert [event["type"] for event in _parse_sse_payloads(response.text)] == ["output", "complete"]
    launch_apply.assert_not_called()
    launch_destroy.assert_not_called()


@pytest.mark.asyncio
async def test_deployment_stream_running_apply_allows_reconnect_without_relaunch(monkeypatch):
    from src.apis import routes_deployment

    user_id = str(uuid.uuid4())
    conn = _make_aws_conn(user_id=user_id)
    deployment = _make_deployment(
        user_id=user_id,
        plan_id=uuid.uuid4(),
        conn_id=conn.id,
        status=DeploymentStatus.RUNNING,
    )
    plan = _make_plan(user_id=user_id, plan_id=deployment.terraform_plan_id)
    mock_db = _mock_db_with_conn(conn)

    mock_deploy_repo = AsyncMock()
    mock_deploy_repo.get_by_id.return_value = deployment
    mock_plan_repo = AsyncMock()
    mock_plan_repo.get_plan.return_value = plan
    launch_apply = MagicMock()
    launch_destroy = MagicMock()

    async def _stream():
        yield {"type": "output", "line": "apply still running", "line_type": "default"}
        yield {"type": "complete", "success": True}

    lock_manager = MagicMock()
    lock_manager.is_locked.return_value = True

    monkeypatch.setattr(routes_deployment, "DeploymentRepository", lambda _db: mock_deploy_repo)
    monkeypatch.setattr(routes_deployment, "TerraformPlanRepository", lambda _db: mock_plan_repo)
    monkeypatch.setattr(routes_deployment, "launch_apply_task", launch_apply)
    monkeypatch.setattr(routes_deployment, "launch_destroy_task", launch_destroy)
    monkeypatch.setattr(routes_deployment, "stream_terraform_deployment_async", lambda **_kwargs: _stream())
    monkeypatch.setattr(routes_deployment.DeploymentLockManager, "get_instance", lambda: lock_manager)

    app = _build_app(mock_db)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(
            "/api/deployment-stream",
            params={
                "deployment_id": str(deployment.id),
                "operation": "apply",
                "user_id": user_id,
            },
        )

    assert response.status_code == 200
    assert [event["type"] for event in _parse_sse_payloads(response.text)] == ["output", "complete"]
    launch_apply.assert_not_called()
    launch_destroy.assert_not_called()


@pytest.mark.asyncio
async def test_deployment_stream_locked_started_operation_does_not_relaunch(monkeypatch):
    from src.apis import routes_deployment

    user_id = str(uuid.uuid4())
    conn = _make_aws_conn(user_id=user_id)
    deployment = _make_deployment(
        user_id=user_id,
        plan_id=uuid.uuid4(),
        conn_id=conn.id,
        status=DeploymentStatus.STARTED,
    )
    plan = _make_plan(user_id=user_id, plan_id=deployment.terraform_plan_id)
    mock_db = _mock_db_with_conn(conn)

    mock_deploy_repo = AsyncMock()
    mock_deploy_repo.get_by_id.return_value = deployment
    mock_plan_repo = AsyncMock()
    mock_plan_repo.get_plan.return_value = plan
    launch_apply = MagicMock()

    async def _stream():
        yield {"type": "complete", "success": True}

    lock_manager = MagicMock()
    lock_manager.is_locked.return_value = True

    monkeypatch.setattr(routes_deployment, "DeploymentRepository", lambda _db: mock_deploy_repo)
    monkeypatch.setattr(routes_deployment, "TerraformPlanRepository", lambda _db: mock_plan_repo)
    monkeypatch.setattr(routes_deployment, "launch_apply_task", launch_apply)
    monkeypatch.setattr(routes_deployment, "stream_terraform_deployment_async", lambda **_kwargs: _stream())
    monkeypatch.setattr(routes_deployment.DeploymentLockManager, "get_instance", lambda: lock_manager)

    app = _build_app(mock_db)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(
            "/api/deployment-stream",
            params={
                "deployment_id": str(deployment.id),
                "operation": "apply",
                "user_id": user_id,
            },
        )

    assert response.status_code == 200
    launch_apply.assert_not_called()


@pytest.mark.asyncio
async def test_deployment_stream_failed_apply_returns_terminal_events_instead_of_409(monkeypatch):
    from src.apis import routes_deployment

    user_id = str(uuid.uuid4())
    conn = _make_aws_conn(user_id=user_id)
    deployment = _make_deployment(
        user_id=user_id,
        plan_id=uuid.uuid4(),
        conn_id=conn.id,
        status=DeploymentStatus.FAILED,
    )
    deployment.output = "line 1\nline 2"
    deployment.error_message = "download failed"
    plan = _make_plan(user_id=user_id, plan_id=deployment.terraform_plan_id)
    mock_db = _mock_db_with_conn(conn)

    mock_deploy_repo = AsyncMock()
    mock_deploy_repo.get_by_id.return_value = deployment
    mock_plan_repo = AsyncMock()
    mock_plan_repo.get_plan.return_value = plan

    monkeypatch.setattr(routes_deployment, "DeploymentRepository", lambda _db: mock_deploy_repo)
    monkeypatch.setattr(routes_deployment, "TerraformPlanRepository", lambda _db: mock_plan_repo)

    app = _build_app(mock_db)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(
            "/api/deployment-stream",
            params={
                "deployment_id": str(deployment.id),
                "operation": "apply",
                "user_id": user_id,
            },
        )

    assert response.status_code == 200
    assert _parse_sse_payloads(response.text) == [
        {"type": "status", "message": "Deployment failed"},
        {"type": "output", "line": "line 1", "line_type": "default"},
        {"type": "output", "line": "line 2", "line_type": "default"},
        {"type": "error", "message": "download failed"},
        {"type": "complete", "success": False},
    ]


@pytest.mark.asyncio
async def test_deployment_stream_surfaces_streaming_errors(monkeypatch):
    from src.apis import routes_deployment

    user_id = str(uuid.uuid4())
    conn = _make_aws_conn(user_id=user_id)
    deployment = _make_deployment(
        user_id=user_id,
        plan_id=uuid.uuid4(),
        conn_id=conn.id,
        status=DeploymentStatus.RUNNING,
    )
    plan = _make_plan(user_id=user_id, plan_id=deployment.terraform_plan_id)
    mock_db = _mock_db_with_conn(conn)

    mock_deploy_repo = AsyncMock()
    mock_deploy_repo.get_by_id.return_value = deployment
    mock_plan_repo = AsyncMock()
    mock_plan_repo.get_plan.return_value = plan

    async def _stream():
        raise RuntimeError("stream exploded")
        yield  # pragma: no cover

    lock_manager = MagicMock()
    lock_manager.is_locked.return_value = True

    monkeypatch.setattr(routes_deployment, "DeploymentRepository", lambda _db: mock_deploy_repo)
    monkeypatch.setattr(routes_deployment, "TerraformPlanRepository", lambda _db: mock_plan_repo)
    monkeypatch.setattr(routes_deployment, "stream_terraform_deployment_async", lambda **_kwargs: _stream())
    monkeypatch.setattr(routes_deployment.DeploymentLockManager, "get_instance", lambda: lock_manager)

    app = _build_app(mock_db)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(
            "/api/deployment-stream",
            params={
                "deployment_id": str(deployment.id),
                "operation": "destroy",
                "user_id": user_id,
            },
        )

    assert response.status_code == 200
    assert _parse_sse_payloads(response.text) == [
        {"type": "error", "message": "stream exploded"}
    ]
