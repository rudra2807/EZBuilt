"""
Tests for Plan Preview — Endpoint Property Tests and Service Cleanup/Error Paths

Feature: terraform-plan-preview
Validates: Requirements 1.2, 1.4, 2.9
"""

import os
import subprocess
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st

from src.database.models import AWSIntegration, IntegrationStatus, TerraformPlan
from src.services.plan_preview_service import preview_terraform_plan

# ---------------------------------------------------------------------------
# Test client setup
# ---------------------------------------------------------------------------

def _make_client():
    """
    Build a minimal FastAPI app with only the deployment router mounted.
    This avoids importing unrelated routers that have broken dependencies
    (e.g. model_instructions) while still exercising the real endpoint code.
    """
    from fastapi import FastAPI
    from src.apis.routes_deployment import router as deployment_router
    from src.database.connection import get_db

    app = FastAPI()

    async def _override_get_db():
        yield MagicMock()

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


# ---------------------------------------------------------------------------
# Property 1: Ownership enforcement
# Feature: terraform-plan-preview
# Validates: Requirements 1.2, 1.4
# ---------------------------------------------------------------------------

@given(st.uuids(), st.uuids())
@settings(max_examples=100, database=None)
def test_ownership_enforcement_returns_404_for_mismatched_user(plan_owner_uuid, requester_uuid):
    """
    For any pair of distinct UUIDs used as plan owner vs requester,
    the endpoint SHALL return HTTP 404. (Property 1)
    """
    # Ensure the two UUIDs are different — if Hypothesis generates the same value,
    # skip that example (ownership check only fires on mismatch).
    if plan_owner_uuid == requester_uuid:
        return

    plan_owner = str(plan_owner_uuid)
    requester = str(requester_uuid)
    plan_id = uuid.uuid4()
    conn_id = uuid.uuid4()

    plan = _make_plan(user_id=plan_owner, plan_id=plan_id)

    with (
        patch("src.apis.routes_deployment.TerraformPlanRepository") as MockPlanRepo,
        patch("src.apis.routes_deployment.AWSIntegrationRepository"),
    ):
        mock_plan_repo = AsyncMock()
        mock_plan_repo.get_plan.return_value = plan
        MockPlanRepo.return_value = mock_plan_repo

        client = _make_client()
        response = client.post(
            "/api/terraform-plan-preview",
            json={
                "user_id": requester,
                "terraform_plan_id": str(plan_id),
                "aws_connection_id": str(conn_id),
            },
        )

    assert response.status_code == 404


# ---------------------------------------------------------------------------
# Helpers for service-level tests
# ---------------------------------------------------------------------------

def _make_completed_process(returncode=0, stdout="", stderr=""):
    result = MagicMock(spec=subprocess.CompletedProcess)
    result.returncode = returncode
    result.stdout = stdout
    result.stderr = stderr
    return result


# ---------------------------------------------------------------------------
# Property 2: Connection validation
# Feature: terraform-plan-preview, Property 2: Connection validation
# Validates: Requirements 1.3, 1.5
# ---------------------------------------------------------------------------

NON_CONNECTED_STATUSES = [s for s in IntegrationStatus if s != IntegrationStatus.CONNECTED]


@given(st.sampled_from(NON_CONNECTED_STATUSES))
@settings(max_examples=50, database=None)
def test_connection_validation_returns_400_for_non_connected_status(non_connected_status):
    """
    For any non-connected AWSIntegration status, the endpoint SHALL return
    HTTP 400 with a non-empty error message. (Property 2)
    """
    user_id = str(uuid.uuid4())
    plan_id = uuid.uuid4()
    conn_id = uuid.uuid4()

    plan = _make_plan(user_id=user_id, plan_id=plan_id)
    conn = _make_aws_conn(user_id=user_id, conn_id=conn_id)
    conn.status = non_connected_status

    with (
        patch("src.apis.routes_deployment.TerraformPlanRepository") as MockPlanRepo,
        patch("src.apis.routes_deployment.AWSIntegrationRepository") as MockAWSRepo,
    ):
        mock_plan_repo = AsyncMock()
        mock_plan_repo.get_plan.return_value = plan
        MockPlanRepo.return_value = mock_plan_repo

        mock_aws_repo = AsyncMock()
        mock_aws_repo.get_by_external_id.return_value = conn
        MockAWSRepo.return_value = mock_aws_repo

        client = _make_client()
        response = client.post(
            "/api/terraform-plan-preview",
            json={
                "user_id": user_id,
                "terraform_plan_id": str(plan_id),
                "aws_connection_id": str(conn_id),
            },
        )

    assert response.status_code == 400
    body = response.json()
    detail = body.get("detail", "")
    assert detail, "Expected a non-empty error message in the response body"


@patch("src.services.plan_preview_service.shutil.rmtree")
@patch("src.services.plan_preview_service.os.path.exists", return_value=True)
@patch("src.services.plan_preview_service.subprocess.run")
@patch("src.services.plan_preview_service.assume_role")
@patch("src.services.plan_preview_service.download_prefix_to_tmp")
def test_plan_preview_service_cleans_up_on_success(
    mock_download, mock_assume_role, mock_subprocess_run, mock_exists, mock_rmtree
):
    """Temp dir is removed after a successful terraform plan run. (Requirement 2.9)"""
    mock_assume_role.return_value = {
        "AccessKeyId": "AKIA...",
        "SecretAccessKey": "secret",
        "SessionToken": "token",
    }
    mock_subprocess_run.side_effect = [
        _make_completed_process(returncode=0, stdout="Terraform initialized"),
        _make_completed_process(returncode=0, stdout="Plan: 1 to add, 0 to change, 0 to destroy."),
    ]

    result = preview_terraform_plan(
        s3_prefix="some/prefix",
        role_arn="arn:aws:iam::123456789012:role/TestRole",
        external_id="ext-id",
        bucket="test-bucket",
        plan_id="test-plan-123",
    )

    assert result.success is True
    mock_rmtree.assert_called_once()
    cleaned_path = mock_rmtree.call_args[0][0]
    # Platform-agnostic check: path should contain terraform-preview-
    assert "terraform-preview-" in cleaned_path


@patch("src.services.plan_preview_service.shutil.rmtree")
@patch("src.services.plan_preview_service.os.path.exists", return_value=True)
@patch("src.services.plan_preview_service.subprocess.run")
@patch("src.services.plan_preview_service.assume_role")
@patch("src.services.plan_preview_service.download_prefix_to_tmp")
def test_plan_preview_service_cleans_up_on_failure(
    mock_download, mock_assume_role, mock_subprocess_run, mock_exists, mock_rmtree
):
    """Temp dir is removed even when terraform plan exits with a non-zero code. (Requirement 2.9)"""
    mock_assume_role.return_value = {
        "AccessKeyId": "AKIA...",
        "SecretAccessKey": "secret",
        "SessionToken": "token",
    }
    mock_subprocess_run.side_effect = [
        _make_completed_process(returncode=0, stdout="Terraform initialized"),
        _make_completed_process(returncode=1, stderr="Error: No valid credential sources found"),
    ]

    result = preview_terraform_plan(
        s3_prefix="some/prefix",
        role_arn="arn:aws:iam::123456789012:role/TestRole",
        external_id="ext-id",
        bucket="test-bucket",
        plan_id="test-plan-456",
    )

    assert result.success is False
    assert "Error" in result.plan_output
    mock_rmtree.assert_called_once()
    cleaned_path = mock_rmtree.call_args[0][0]
    # Platform-agnostic check: path should contain terraform-preview-
    assert "terraform-preview-" in cleaned_path


# ---------------------------------------------------------------------------
# Property 3: Response schema invariant
# Feature: terraform-plan-preview, Property 3: Response schema invariant
# Validates: Requirements 1.6, 1.7
# ---------------------------------------------------------------------------

@given(st.booleans(), st.text())
@settings(max_examples=100, database=None)
@patch.dict(os.environ, {"EZBUILT_TERRAFORM_SOURCE_BUCKET": "test-bucket"})
def test_response_schema_invariant_for_valid_request(service_success, service_output):
    """
    For any valid request (plan exists, connection is connected, both belong to the
    requesting user), the endpoint SHALL return HTTP 200 with a JSON body containing
    a boolean `success` field and a string `plan_output` field. (Property 3)
    """
    from src.services.plan_preview_service import PlanPreviewResult

    user_id = str(uuid.uuid4())
    plan_id = uuid.uuid4()
    conn_id = uuid.uuid4()

    plan = _make_plan(user_id=user_id, plan_id=plan_id)
    conn = _make_aws_conn(user_id=user_id, conn_id=conn_id)

    mock_result = PlanPreviewResult(success=service_success, plan_output=service_output)

    with (
        patch("src.apis.routes_deployment.TerraformPlanRepository") as MockPlanRepo,
        patch("src.apis.routes_deployment.AWSIntegrationRepository") as MockAWSRepo,
        patch("src.apis.routes_deployment.preview_terraform_plan", return_value=mock_result),
    ):
        mock_plan_repo = AsyncMock()
        mock_plan_repo.get_plan.return_value = plan
        MockPlanRepo.return_value = mock_plan_repo

        mock_aws_repo = AsyncMock()
        mock_aws_repo.get_by_external_id.return_value = conn
        MockAWSRepo.return_value = mock_aws_repo

        client = _make_client()
        response = client.post(
            "/api/terraform-plan-preview",
            json={
                "user_id": user_id,
                "terraform_plan_id": str(plan_id),
                "aws_connection_id": str(conn_id),
            },
        )

    assert response.status_code == 200
    body = response.json()
    assert isinstance(body.get("success"), bool), "Expected `success` to be a boolean"
    assert isinstance(body.get("plan_output"), str), "Expected `plan_output` to be a string"
    assert body["success"] == service_success
    assert body["plan_output"] == service_output


# ---------------------------------------------------------------------------
# Unit tests: Endpoint validation
# Feature: terraform-plan-preview
# Validates: Requirements 1.4, 1.5, 1.6
# ---------------------------------------------------------------------------

def test_preview_endpoint_returns_404_for_unknown_plan():
    """
    When the TerraformPlan does not exist (repo returns None), the endpoint
    SHALL return HTTP 404. (Requirement 1.4)
    """
    user_id = str(uuid.uuid4())
    plan_id = uuid.uuid4()
    conn_id = uuid.uuid4()

    with (
        patch("src.apis.routes_deployment.TerraformPlanRepository") as MockPlanRepo,
        patch("src.apis.routes_deployment.AWSIntegrationRepository"),
    ):
        mock_plan_repo = AsyncMock()
        mock_plan_repo.get_plan.return_value = None
        MockPlanRepo.return_value = mock_plan_repo

        client = _make_client()
        response = client.post(
            "/api/terraform-plan-preview",
            json={
                "user_id": user_id,
                "terraform_plan_id": str(plan_id),
                "aws_connection_id": str(conn_id),
            },
        )

    assert response.status_code == 404


def test_preview_endpoint_returns_400_for_disconnected_connection():
    """
    When the AWSIntegration exists and belongs to the user but has a non-connected
    status, the endpoint SHALL return HTTP 400 with a descriptive message. (Requirement 1.5)
    """
    user_id = str(uuid.uuid4())
    plan_id = uuid.uuid4()
    conn_id = uuid.uuid4()

    plan = _make_plan(user_id=user_id, plan_id=plan_id)
    conn = _make_aws_conn(user_id=user_id, conn_id=conn_id)
    conn.status = IntegrationStatus.FAILED

    with (
        patch("src.apis.routes_deployment.TerraformPlanRepository") as MockPlanRepo,
        patch("src.apis.routes_deployment.AWSIntegrationRepository") as MockAWSRepo,
    ):
        mock_plan_repo = AsyncMock()
        mock_plan_repo.get_plan.return_value = plan
        MockPlanRepo.return_value = mock_plan_repo

        mock_aws_repo = AsyncMock()
        mock_aws_repo.get_by_external_id.return_value = conn
        MockAWSRepo.return_value = mock_aws_repo

        client = _make_client()
        response = client.post(
            "/api/terraform-plan-preview",
            json={
                "user_id": user_id,
                "terraform_plan_id": str(plan_id),
                "aws_connection_id": str(conn_id),
            },
        )

    assert response.status_code == 400
    body = response.json()
    assert body.get("detail"), "Expected a non-empty error message"


@patch.dict(os.environ, {"EZBUILT_TERRAFORM_SOURCE_BUCKET": "test-bucket"})
def test_preview_endpoint_returns_200_with_schema():
    """
    When all validations pass and the service returns a result, the endpoint
    SHALL return HTTP 200 with a JSON body containing boolean `success` and
    string `plan_output`. (Requirement 1.6)
    """
    from src.services.plan_preview_service import PlanPreviewResult

    user_id = str(uuid.uuid4())
    plan_id = uuid.uuid4()
    conn_id = uuid.uuid4()

    plan = _make_plan(user_id=user_id, plan_id=plan_id)
    conn = _make_aws_conn(user_id=user_id, conn_id=conn_id)
    mock_result = PlanPreviewResult(
        success=True,
        plan_output="Plan: 1 to add, 0 to change, 0 to destroy.",
    )

    with (
        patch("src.apis.routes_deployment.TerraformPlanRepository") as MockPlanRepo,
        patch("src.apis.routes_deployment.AWSIntegrationRepository") as MockAWSRepo,
        patch("src.apis.routes_deployment.preview_terraform_plan", return_value=mock_result),
    ):
        mock_plan_repo = AsyncMock()
        mock_plan_repo.get_plan.return_value = plan
        MockPlanRepo.return_value = mock_plan_repo

        mock_aws_repo = AsyncMock()
        mock_aws_repo.get_by_external_id.return_value = conn
        MockAWSRepo.return_value = mock_aws_repo

        client = _make_client()
        response = client.post(
            "/api/terraform-plan-preview",
            json={
                "user_id": user_id,
                "terraform_plan_id": str(plan_id),
                "aws_connection_id": str(conn_id),
            },
        )

    assert response.status_code == 200
    body = response.json()
    assert isinstance(body.get("success"), bool)
    assert isinstance(body.get("plan_output"), str)
    assert body["success"] is True
    assert "Plan:" in body["plan_output"]
