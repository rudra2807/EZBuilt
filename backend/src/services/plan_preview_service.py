"""
Plan Preview Service

Executes `terraform plan` in an isolated temp directory and returns the output
without persisting any state. Mirrors the validate_terraform_from_s3 pattern
but adds IAM role assumption and runs terraform plan instead of terraform validate.
"""

import os
import logging
import shutil
import subprocess
import time

from pydantic import BaseModel

from src.services.aws_conn import assume_role
from src.services.s3_service import download_prefix_to_tmp
from src.services.terraform_utils import get_terraform_temp_dir
from src.utilities.text_utils import strip_ansi_codes

logger = logging.getLogger(__name__)

PLAN_TIMEOUT_SECONDS = 120


class PlanPreviewResult(BaseModel):
    success: bool
    plan_output: str


def prepare_preview_workspace(
    s3_prefix: str,
    role_arn: str,
    external_id: str,
    bucket: str,
    plan_id: str,
) -> tuple[str, dict[str, str]]:
    """Download preview files and assemble the AWS-backed terraform env."""
    tmp_dir = get_terraform_temp_dir('preview', plan_id)

    logger.info(f"Downloading files from s3://{bucket}/{s3_prefix} to {tmp_dir}")
    download_prefix_to_tmp(bucket, s3_prefix, tmp_dir)

    logger.info(f"Assuming role {role_arn}")
    creds = assume_role(role_arn, external_id)

    env = os.environ.copy()
    env.update({
        "AWS_ACCESS_KEY_ID": creds["AccessKeyId"],
        "AWS_SECRET_ACCESS_KEY": creds["SecretAccessKey"],
        "AWS_SESSION_TOKEN": creds["SessionToken"],
    })
    return tmp_dir, env


def cleanup_preview_workspace(tmp_dir: str) -> None:
    """Remove preview temp directory if it exists."""
    try:
        if os.path.exists(tmp_dir):
            shutil.rmtree(tmp_dir)
            logger.info(f"Cleaned up {tmp_dir}")
    except Exception as cleanup_err:
        logger.error(f"Failed to cleanup {tmp_dir}: {cleanup_err}")


def preview_terraform_plan(
    s3_prefix: str,
    role_arn: str,
    external_id: str,
    bucket: str,
    plan_id: str,
) -> PlanPreviewResult:
    """
    Run `terraform plan` in an isolated temp directory and return the output.

    Flow:
    1. Download all files (including terraform.tfstate if present) from S3
       into {tmp_base}/terraform-preview-{plan_id}
    2. Assume the IAM role
    3. Run terraform init (with shared 120s deadline)
    4. Run terraform plan -no-color -input=false (with remaining deadline)
    5. Strip ANSI codes from output
    6. Clean up temp dir in finally block

    Args:
        s3_prefix: S3 prefix containing Terraform files
        role_arn: IAM role ARN to assume
        external_id: External ID for role assumption
        bucket: S3 bucket name
        plan_id: Unique identifier for the plan operation

    Returns:
        PlanPreviewResult with success flag and plan output text
    """
    tmp_dir = get_terraform_temp_dir('preview', plan_id)

    try:
        tmp_dir, env = prepare_preview_workspace(
            s3_prefix=s3_prefix,
            role_arn=role_arn,
            external_id=external_id,
            bucket=bucket,
            plan_id=plan_id,
        )

        # Shared 120-second wall-clock deadline
        deadline = time.monotonic() + PLAN_TIMEOUT_SECONDS

        # --- terraform init ---
        init_timeout = deadline - time.monotonic()
        if init_timeout <= 0:
            return PlanPreviewResult(
                success=False,
                plan_output="Plan preview timed out after 120 seconds",
            )

        logger.info(f"Running terraform init in {tmp_dir}")
        init_result = subprocess.run(
            ["terraform", "init"],
            cwd=tmp_dir,
            env=env,
            capture_output=True,
            text=True,
            timeout=init_timeout,
        )

        if init_result.returncode != 0:
            error = strip_ansi_codes(
                init_result.stderr if init_result.stderr.strip() else init_result.stdout
            )
            logger.error(f"Terraform init failed: {error}")
            return PlanPreviewResult(success=False, plan_output=error)

        # --- terraform plan ---
        plan_timeout = deadline - time.monotonic()
        if plan_timeout <= 0:
            return PlanPreviewResult(
                success=False,
                plan_output="Plan preview timed out after 120 seconds",
            )

        logger.info(f"Running terraform plan in {tmp_dir}")
        plan_result = subprocess.run(
            ["terraform", "plan", "-no-color", "-input=false"],
            cwd=tmp_dir,
            env=env,
            capture_output=True,
            text=True,
            timeout=plan_timeout,
        )

        if plan_result.returncode != 0:
            error = strip_ansi_codes(
                plan_result.stderr if plan_result.stderr.strip() else plan_result.stdout
            )
            logger.error(f"Terraform plan failed: {error}")
            return PlanPreviewResult(success=False, plan_output=error)

        output = strip_ansi_codes(
            plan_result.stderr if plan_result.stderr.strip() else plan_result.stdout
        )
        logger.info("Terraform plan succeeded")
        return PlanPreviewResult(success=True, plan_output=output)

    except subprocess.TimeoutExpired:
        logger.error("Terraform plan preview timed out after 120 seconds")
        return PlanPreviewResult(
            success=False,
            plan_output="Plan preview timed out after 120 seconds",
        )

    except Exception as e:
        logger.error(f"Unexpected error during plan preview: {str(e)}", exc_info=True)
        return PlanPreviewResult(success=False, plan_output=str(e))

    finally:
        cleanup_preview_workspace(tmp_dir)
