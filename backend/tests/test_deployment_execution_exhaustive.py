import json
import shutil
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, call

import pytest

from src.database.models import DeploymentStatus
from src.services import deployment_service


def _write_tfstate(tmp_path: Path, resources: list[dict]) -> Path:
    tfstate_path = tmp_path / "terraform.tfstate"
    tfstate_path.write_text(json.dumps({"resources": resources}), encoding="utf-8")
    return tfstate_path


@pytest.fixture
def workspace_tmp_dir():
    base_dir = Path("backend/tests/_tmp_deployment_exec")
    base_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir = base_dir / f"case-{uuid.uuid4().hex}"
    tmp_dir.mkdir()
    try:
        yield tmp_dir
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


@pytest.fixture
def service_harness(monkeypatch, workspace_tmp_dir):
    monkeypatch.setenv("EZBUILT_TERRAFORM_SOURCE_BUCKET", "test-bucket")

    lock_manager = MagicMock()
    lock_manager.acquire_lock = AsyncMock(return_value=True)
    lock_manager.release_lock = AsyncMock()

    update_status = AsyncMock()
    download = MagicMock(return_value=["main.tf", "variables.tf"])
    assume_role = MagicMock(
        return_value={
            "AccessKeyId": "AKIA_TEST",
            "SecretAccessKey": "secret",
            "SessionToken": "token",
        }
    )
    execute_init = MagicMock(return_value={"success": True, "output": "init ok"})
    execute_plan = MagicMock(return_value={"success": True, "output": "plan ok"})
    execute_apply = MagicMock(return_value={"success": True, "output": "apply ok"})
    execute_destroy = MagicMock(return_value={"success": True, "output": "destroy ok"})
    upload_tfstate = MagicMock()
    clear_output_queue = MagicMock()
    rmtree = MagicMock()

    monkeypatch.setattr(deployment_service, "_update_deployment_status", update_status)
    monkeypatch.setattr(deployment_service, "get_terraform_temp_dir", lambda *_args: str(workspace_tmp_dir))
    monkeypatch.setattr(deployment_service, "download_prefix_to_tmp", download)
    monkeypatch.setattr(deployment_service, "assume_role", assume_role)
    monkeypatch.setattr(deployment_service, "_upload_tfstate_to_s3", upload_tfstate)
    monkeypatch.setattr(deployment_service.DeploymentLockManager, "get_instance", lambda: lock_manager)
    monkeypatch.setattr(deployment_service.terraform_executor, "execute_terraform_init", execute_init)
    monkeypatch.setattr(deployment_service.terraform_executor, "execute_terraform_plan", execute_plan)
    monkeypatch.setattr(deployment_service.terraform_executor, "execute_terraform_apply", execute_apply)
    monkeypatch.setattr(deployment_service.terraform_executor, "execute_terraform_destroy", execute_destroy)
    monkeypatch.setattr(deployment_service.terraform_executor, "clear_output_queue", clear_output_queue)
    monkeypatch.setattr(deployment_service.shutil, "rmtree", rmtree)
    monkeypatch.setattr(deployment_service, "strip_ansi_codes", lambda value: value)

    return SimpleNamespace(
        tmp_path=workspace_tmp_dir,
        lock_manager=lock_manager,
        update_status=update_status,
        download=download,
        assume_role=assume_role,
        execute_init=execute_init,
        execute_plan=execute_plan,
        execute_apply=execute_apply,
        execute_destroy=execute_destroy,
        upload_tfstate=upload_tfstate,
        clear_output_queue=clear_output_queue,
        rmtree=rmtree,
    )


@pytest.mark.asyncio
async def test_update_deployment_status_uses_short_lived_session(monkeypatch):
    deployment_id = uuid.uuid4()
    session = object()
    repo = AsyncMock()

    class _SessionContext:
        async def __aenter__(self):
            return session

        async def __aexit__(self, exc_type, exc, tb):
            return False

    monkeypatch.setattr(deployment_service, "AsyncSessionLocal", lambda: _SessionContext())
    monkeypatch.setattr(deployment_service, "DeploymentRepository", lambda db: repo if db is session else None)

    await deployment_service._update_deployment_status(
        deployment_id,
        DeploymentStatus.SUCCESS,
        output="ok",
        error_message=None,
    )

    repo.update_status.assert_awaited_once_with(
        deployment_id,
        DeploymentStatus.SUCCESS,
        output="ok",
        error_message=None,
    )


def test_upload_tfstate_to_s3_reads_state_file_and_uploads(monkeypatch, workspace_tmp_dir):
    tfstate_path = workspace_tmp_dir / "terraform.tfstate"
    tfstate_path.write_text('{"resources": []}', encoding="utf-8")
    upload = MagicMock()

    monkeypatch.setattr("src.services.s3_service.upload_terraform_files", upload)

    deployment_service._upload_tfstate_to_s3("bucket", "prefix", str(tfstate_path))

    upload.assert_called_once_with(
        bucket="bucket",
        prefix="prefix",
        files={"terraform.tfstate": '{"resources": []}'},
    )


@pytest.mark.asyncio
async def test_apply_fails_without_bucket_before_lock(monkeypatch, service_harness):
    deployment_id = uuid.uuid4()
    monkeypatch.delenv("EZBUILT_TERRAFORM_SOURCE_BUCKET", raising=False)
    monkeypatch.delenv("TERRAFORM_SOURCE_BUCKET", raising=False)

    await deployment_service.execute_terraform_apply(
        deployment_id=deployment_id,
        terraform_plan_id=uuid.uuid4(),
        s3_prefix="plans/test",
        role_arn="arn:aws:iam::123456789012:role/TestRole",
        external_id="ext-id",
    )

    service_harness.update_status.assert_awaited_once_with(
        deployment_id,
        DeploymentStatus.FAILED,
        error_message="EZBUILT_TERRAFORM_SOURCE_BUCKET environment variable not set",
    )
    service_harness.lock_manager.acquire_lock.assert_not_awaited()
    service_harness.clear_output_queue.assert_not_called()


@pytest.mark.asyncio
async def test_apply_fails_when_lock_is_already_held(service_harness):
    deployment_id = uuid.uuid4()
    service_harness.lock_manager.acquire_lock.return_value = False

    await deployment_service.execute_terraform_apply(
        deployment_id=deployment_id,
        terraform_plan_id=uuid.uuid4(),
        s3_prefix="plans/test",
        role_arn="arn:aws:iam::123456789012:role/TestRole",
        external_id="ext-id",
    )

    service_harness.update_status.assert_awaited_once_with(
        deployment_id,
        DeploymentStatus.FAILED,
        error_message="Another operation is already in progress for this deployment",
    )
    service_harness.lock_manager.release_lock.assert_not_awaited()
    service_harness.clear_output_queue.assert_not_called()


@pytest.mark.asyncio
async def test_apply_marks_failed_when_s3_download_fails(service_harness):
    deployment_id = uuid.uuid4()
    service_harness.download.side_effect = deployment_service.S3ServiceError("download blew up")

    await deployment_service.execute_terraform_apply(
        deployment_id=deployment_id,
        terraform_plan_id=uuid.uuid4(),
        s3_prefix="plans/test",
        role_arn="arn:aws:iam::123456789012:role/TestRole",
        external_id="ext-id",
    )

    assert service_harness.update_status.await_args_list == [
        call(deployment_id, DeploymentStatus.RUNNING),
        call(
            deployment_id,
            DeploymentStatus.FAILED,
            error_message="S3 download failed: download blew up",
        ),
    ]
    service_harness.clear_output_queue.assert_called_once_with(str(deployment_id))
    service_harness.lock_manager.release_lock.assert_awaited_once_with(deployment_id)


@pytest.mark.asyncio
async def test_apply_marks_failed_when_init_fails(service_harness):
    deployment_id = uuid.uuid4()
    service_harness.execute_init.return_value = {"success": False, "output": "init failed"}

    await deployment_service.execute_terraform_apply(
        deployment_id=deployment_id,
        terraform_plan_id=uuid.uuid4(),
        s3_prefix="plans/test",
        role_arn="arn:aws:iam::123456789012:role/TestRole",
        external_id="ext-id",
    )

    assert service_harness.update_status.await_args_list == [
        call(deployment_id, DeploymentStatus.RUNNING),
        call(
            deployment_id,
            DeploymentStatus.FAILED,
            error_message="Init failed: init failed",
        ),
    ]
    service_harness.execute_plan.assert_not_called()
    service_harness.execute_apply.assert_not_called()


@pytest.mark.asyncio
async def test_apply_marks_failed_when_plan_fails(service_harness):
    deployment_id = uuid.uuid4()
    service_harness.execute_plan.return_value = {"success": False, "output": "plan failed"}

    await deployment_service.execute_terraform_apply(
        deployment_id=deployment_id,
        terraform_plan_id=uuid.uuid4(),
        s3_prefix="plans/test",
        role_arn="arn:aws:iam::123456789012:role/TestRole",
        external_id="ext-id",
    )

    assert service_harness.update_status.await_args_list == [
        call(deployment_id, DeploymentStatus.RUNNING),
        call(
            deployment_id,
            DeploymentStatus.FAILED,
            error_message="Plan failed: plan failed",
        ),
    ]
    service_harness.execute_apply.assert_not_called()


@pytest.mark.asyncio
async def test_apply_marks_success_and_uploads_tfstate(service_harness):
    deployment_id = uuid.uuid4()
    tfstate_path = _write_tfstate(service_harness.tmp_path, [{"type": "aws_s3_bucket"}])

    await deployment_service.execute_terraform_apply(
        deployment_id=deployment_id,
        terraform_plan_id=uuid.uuid4(),
        s3_prefix="plans/test",
        role_arn="arn:aws:iam::123456789012:role/TestRole",
        external_id="ext-id",
    )

    assert service_harness.update_status.await_args_list == [
        call(deployment_id, DeploymentStatus.RUNNING),
        call(deployment_id, DeploymentStatus.SUCCESS, output="apply ok"),
    ]
    service_harness.upload_tfstate.assert_called_once_with(
        bucket="test-bucket",
        s3_prefix="plans/test",
        tfstate_path=str(tfstate_path),
    )
    service_harness.clear_output_queue.assert_called_once_with(str(deployment_id))
    service_harness.lock_manager.release_lock.assert_awaited_once_with(deployment_id)
    service_harness.rmtree.assert_called_once_with(str(service_harness.tmp_path))


@pytest.mark.asyncio
async def test_apply_success_ignores_tfstate_upload_failure(service_harness):
    deployment_id = uuid.uuid4()
    _write_tfstate(service_harness.tmp_path, [{"type": "aws_s3_bucket"}])
    service_harness.upload_tfstate.side_effect = RuntimeError("upload failed")

    await deployment_service.execute_terraform_apply(
        deployment_id=deployment_id,
        terraform_plan_id=uuid.uuid4(),
        s3_prefix="plans/test",
        role_arn="arn:aws:iam::123456789012:role/TestRole",
        external_id="ext-id",
    )

    assert service_harness.update_status.await_args_list[-1] == call(
        deployment_id,
        DeploymentStatus.SUCCESS,
        output="apply ok",
    )


@pytest.mark.asyncio
async def test_apply_failure_without_resources_skips_rollback(service_harness):
    deployment_id = uuid.uuid4()
    service_harness.execute_apply.return_value = {"success": False, "output": "apply failed"}

    await deployment_service.execute_terraform_apply(
        deployment_id=deployment_id,
        terraform_plan_id=uuid.uuid4(),
        s3_prefix="plans/test",
        role_arn="arn:aws:iam::123456789012:role/TestRole",
        external_id="ext-id",
    )

    assert service_harness.update_status.await_args_list == [
        call(deployment_id, DeploymentStatus.RUNNING),
        call(
            deployment_id,
            DeploymentStatus.FAILED,
            error_message="Apply failed: apply failed",
        ),
    ]
    service_harness.execute_destroy.assert_not_called()


@pytest.mark.asyncio
async def test_apply_failure_rolls_back_partial_resources_successfully(service_harness):
    deployment_id = uuid.uuid4()
    tfstate_path = _write_tfstate(service_harness.tmp_path, [{"type": "aws_s3_bucket"}])
    service_harness.execute_apply.return_value = {"success": False, "output": "apply failed"}
    service_harness.execute_destroy.return_value = {"success": True, "output": "destroy ok"}

    await deployment_service.execute_terraform_apply(
        deployment_id=deployment_id,
        terraform_plan_id=uuid.uuid4(),
        s3_prefix="plans/test",
        role_arn="arn:aws:iam::123456789012:role/TestRole",
        external_id="ext-id",
    )

    assert service_harness.update_status.await_args_list == [
        call(deployment_id, DeploymentStatus.RUNNING),
        call(
            deployment_id,
            DeploymentStatus.ROLLING_BACK,
            error_message="Apply failed, rolling back: apply failed",
        ),
        call(
            deployment_id,
            DeploymentStatus.ROLLED_BACK,
            error_message="Apply failed and resources were rolled back: apply failed",
        ),
    ]
    service_harness.execute_destroy.assert_called_once()
    service_harness.upload_tfstate.assert_called_once_with(
        bucket="test-bucket",
        s3_prefix="plans/test",
        tfstate_path=str(tfstate_path),
    )


@pytest.mark.asyncio
async def test_apply_failure_marks_rollback_failed_when_destroy_errors(service_harness):
    deployment_id = uuid.uuid4()
    _write_tfstate(service_harness.tmp_path, [{"type": "aws_s3_bucket"}])
    service_harness.execute_apply.return_value = {"success": False, "output": "apply failed"}
    service_harness.execute_destroy.return_value = {"success": False, "output": "destroy failed"}

    await deployment_service.execute_terraform_apply(
        deployment_id=deployment_id,
        terraform_plan_id=uuid.uuid4(),
        s3_prefix="plans/test",
        role_arn="arn:aws:iam::123456789012:role/TestRole",
        external_id="ext-id",
    )

    assert service_harness.update_status.await_args_list == [
        call(deployment_id, DeploymentStatus.RUNNING),
        call(
            deployment_id,
            DeploymentStatus.ROLLING_BACK,
            error_message="Apply failed, rolling back: apply failed",
        ),
        call(
            deployment_id,
            DeploymentStatus.ROLLBACK_FAILED,
            error_message=(
                "Apply failed: apply failed\n\n"
                "Rollback also failed: destroy failed\n\n"
                "WARNING: Partial resources may still exist in AWS!"
            ),
        ),
    ]


@pytest.mark.asyncio
async def test_apply_marks_failed_on_unexpected_exception(service_harness):
    deployment_id = uuid.uuid4()
    service_harness.assume_role.side_effect = RuntimeError("creds exploded")

    await deployment_service.execute_terraform_apply(
        deployment_id=deployment_id,
        terraform_plan_id=uuid.uuid4(),
        s3_prefix="plans/test",
        role_arn="arn:aws:iam::123456789012:role/TestRole",
        external_id="ext-id",
    )

    assert service_harness.update_status.await_args_list == [
        call(deployment_id, DeploymentStatus.RUNNING),
        call(
            deployment_id,
            DeploymentStatus.FAILED,
            error_message="Unexpected error: creds exploded",
        ),
    ]
    service_harness.clear_output_queue.assert_called_once_with(str(deployment_id))
    service_harness.lock_manager.release_lock.assert_awaited_once_with(deployment_id)


@pytest.mark.asyncio
async def test_destroy_fails_when_lock_is_already_held(service_harness):
    deployment_id = uuid.uuid4()
    service_harness.lock_manager.acquire_lock.return_value = False

    await deployment_service.execute_terraform_destroy(
        deployment_id=deployment_id,
        role_arn="arn:aws:iam::123456789012:role/TestRole",
        external_id="ext-id",
        s3_prefix="plans/test",
    )

    service_harness.update_status.assert_awaited_once_with(
        deployment_id,
        DeploymentStatus.DESTROY_FAILED,
        error_message="Another operation is already in progress for this deployment",
    )
    service_harness.lock_manager.release_lock.assert_not_awaited()


@pytest.mark.asyncio
async def test_destroy_marks_failed_when_bucket_is_missing(monkeypatch, service_harness):
    deployment_id = uuid.uuid4()
    monkeypatch.delenv("EZBUILT_TERRAFORM_SOURCE_BUCKET", raising=False)
    monkeypatch.delenv("TERRAFORM_SOURCE_BUCKET", raising=False)

    await deployment_service.execute_terraform_destroy(
        deployment_id=deployment_id,
        role_arn="arn:aws:iam::123456789012:role/TestRole",
        external_id="ext-id",
        s3_prefix="plans/test",
    )

    assert service_harness.update_status.await_args_list == [
        call(deployment_id, DeploymentStatus.RUNNING),
        call(
            deployment_id,
            DeploymentStatus.DESTROY_FAILED,
            error_message="Unexpected error: EZBUILT_TERRAFORM_SOURCE_BUCKET environment variable not set",
        ),
    ]
    service_harness.clear_output_queue.assert_called_once_with(str(deployment_id))
    service_harness.lock_manager.release_lock.assert_awaited_once_with(deployment_id)


@pytest.mark.asyncio
async def test_destroy_marks_failed_when_s3_download_fails(service_harness):
    deployment_id = uuid.uuid4()
    service_harness.download.side_effect = deployment_service.S3ServiceError("download blew up")

    await deployment_service.execute_terraform_destroy(
        deployment_id=deployment_id,
        role_arn="arn:aws:iam::123456789012:role/TestRole",
        external_id="ext-id",
        s3_prefix="plans/test",
    )

    assert service_harness.update_status.await_args_list == [
        call(deployment_id, DeploymentStatus.RUNNING),
        call(
            deployment_id,
            DeploymentStatus.DESTROY_FAILED,
            error_message="S3 download failed: download blew up",
        ),
    ]


@pytest.mark.asyncio
async def test_destroy_marks_failed_when_init_fails(service_harness):
    deployment_id = uuid.uuid4()
    service_harness.execute_init.return_value = {"success": False, "output": "init failed"}

    await deployment_service.execute_terraform_destroy(
        deployment_id=deployment_id,
        role_arn="arn:aws:iam::123456789012:role/TestRole",
        external_id="ext-id",
        s3_prefix="plans/test",
    )

    assert service_harness.update_status.await_args_list == [
        call(deployment_id, DeploymentStatus.RUNNING),
        call(
            deployment_id,
            DeploymentStatus.DESTROY_FAILED,
            error_message="Init failed: init failed",
        ),
    ]
    service_harness.execute_destroy.assert_not_called()


@pytest.mark.asyncio
async def test_destroy_marks_destroyed_on_success(service_harness):
    deployment_id = uuid.uuid4()

    await deployment_service.execute_terraform_destroy(
        deployment_id=deployment_id,
        role_arn="arn:aws:iam::123456789012:role/TestRole",
        external_id="ext-id",
        s3_prefix="plans/test",
    )

    assert service_harness.update_status.await_args_list == [
        call(deployment_id, DeploymentStatus.RUNNING),
        call(deployment_id, DeploymentStatus.DESTROYED, output="destroy ok"),
    ]
    service_harness.clear_output_queue.assert_called_once_with(str(deployment_id))
    service_harness.lock_manager.release_lock.assert_awaited_once_with(deployment_id)


@pytest.mark.asyncio
async def test_destroy_marks_failed_when_destroy_command_fails(service_harness):
    deployment_id = uuid.uuid4()
    service_harness.execute_destroy.return_value = {"success": False, "output": "destroy failed"}

    await deployment_service.execute_terraform_destroy(
        deployment_id=deployment_id,
        role_arn="arn:aws:iam::123456789012:role/TestRole",
        external_id="ext-id",
        s3_prefix="plans/test",
    )

    assert service_harness.update_status.await_args_list == [
        call(deployment_id, DeploymentStatus.RUNNING),
        call(
            deployment_id,
            DeploymentStatus.DESTROY_FAILED,
            error_message="Destroy failed: destroy failed",
        ),
    ]


@pytest.mark.asyncio
async def test_destroy_marks_failed_on_unexpected_exception(service_harness):
    deployment_id = uuid.uuid4()
    service_harness.assume_role.side_effect = RuntimeError("creds exploded")

    await deployment_service.execute_terraform_destroy(
        deployment_id=deployment_id,
        role_arn="arn:aws:iam::123456789012:role/TestRole",
        external_id="ext-id",
        s3_prefix="plans/test",
    )

    assert service_harness.update_status.await_args_list == [
        call(deployment_id, DeploymentStatus.RUNNING),
        call(
            deployment_id,
            DeploymentStatus.DESTROY_FAILED,
            error_message="Unexpected error: creds exploded",
        ),
    ]
    service_harness.clear_output_queue.assert_called_once_with(str(deployment_id))
    service_harness.lock_manager.release_lock.assert_awaited_once_with(deployment_id)
