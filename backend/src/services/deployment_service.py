"""
Deployment Service Layer for Terraform Execution

This module provides functions for executing Terraform apply and destroy operations
in background tasks, with S3 file downloads, AWS role assumption, and status tracking.
Also includes Terraform validation utilities.
"""

import asyncio
import os
import logging
import uuid
import shutil
from src.database.models import DeploymentStatus
from src.database.repositories import DeploymentRepository
from src.database.connection import AsyncSessionLocal
from src.services.s3_service import download_prefix_to_tmp, S3ServiceError
from src.services.aws_conn import assume_role
from src.services.deployment_lock import DeploymentLockManager
from src.services import terraform_executor
from src.services.terraform_utils import get_terraform_temp_dir
from src.utilities.text_utils import strip_ansi_codes

# Configure logging
logger = logging.getLogger(__name__)


async def _update_deployment_status(
    deployment_id: uuid.UUID,
    status: DeploymentStatus,
    output: str | None = None,
    error_message: str | None = None,
) -> None:
    """Use a short-lived session for deployment status updates."""
    async with AsyncSessionLocal() as db:
        repo = DeploymentRepository(db)
        await repo.update_status(
            deployment_id,
            status,
            output=output,
            error_message=error_message,
        )


def _upload_tfstate_to_s3(bucket: str, s3_prefix: str, tfstate_path: str) -> None:
    """Upload terraform state to S3 from disk."""
    with open(tfstate_path, 'r') as f:
        tfstate_content = f.read()

    from src.services.s3_service import upload_terraform_files
    upload_terraform_files(
        bucket=bucket,
        prefix=s3_prefix,
        files={"terraform.tfstate": tfstate_content}
    )


async def execute_terraform_apply(
    deployment_id: uuid.UUID,
    terraform_plan_id: uuid.UUID,
    s3_prefix: str,
    role_arn: str,
    external_id: str,
):
    """
    Execute Terraform apply in background task.
    
    Flow:
    1. Acquire execution lock for deployment
    2. Update status to RUNNING
    3. Download files from S3 to /tmp/{deployment_id}/
    4. Assume AWS role
    5. Run terraform init
    6. Run terraform plan
    7. Run terraform apply
    8. Update status to SUCCESS or FAILED
    9. Cleanup temp directory
    10. Release execution lock
    
    Args:
        deployment_id: UUID of the deployment record
        terraform_plan_id: UUID of the terraform plan
        s3_prefix: S3 prefix containing Terraform files
        role_arn: AWS IAM role ARN to assume
        external_id: External ID for role assumption
    """
    tmp_dir = get_terraform_temp_dir('deploy', str(deployment_id))
    bucket = os.environ.get("EZBUILT_TERRAFORM_SOURCE_BUCKET") or os.environ.get("TERRAFORM_SOURCE_BUCKET")
    
    if not bucket:
        error_msg = "EZBUILT_TERRAFORM_SOURCE_BUCKET environment variable not set"
        logger.error(error_msg, extra={"deployment_id": str(deployment_id)})
        await _update_deployment_status(
            deployment_id,
            DeploymentStatus.FAILED,
            error_message=error_msg
        )
        return
    
    # Acquire execution lock
    lock_manager = DeploymentLockManager.get_instance()
    if not await lock_manager.acquire_lock(deployment_id, timeout=0):
        error_msg = "Another operation is already in progress for this deployment"
        logger.warning(
            f"Cannot execute apply: deployment {deployment_id} already locked",
            extra={"deployment_id": str(deployment_id)}
        )
        await _update_deployment_status(
            deployment_id,
            DeploymentStatus.FAILED,
            error_message=error_msg
        )
        return

    try:
        logger.info(
            f"Starting deployment {deployment_id} for plan {terraform_plan_id}",
            extra={
                "deployment_id": str(deployment_id),
                "terraform_plan_id": str(terraform_plan_id)
            }
        )

        # Update status to RUNNING
        await _update_deployment_status(deployment_id, DeploymentStatus.RUNNING)

        # Download files from S3
        logger.info(
            f"Downloading files from s3://{bucket}/{s3_prefix}",
            extra={
                "bucket": bucket,
                "prefix": s3_prefix,
                "deployment_id": str(deployment_id)
            }
        )
        try:
            downloaded_files = await asyncio.to_thread(
                download_prefix_to_tmp,
                bucket,
                s3_prefix,
                tmp_dir,
            )
            logger.info(
                f"Downloaded {len(downloaded_files)} files to {tmp_dir}",
                extra={
                    "file_count": len(downloaded_files),
                    "tmp_dir": tmp_dir,
                    "deployment_id": str(deployment_id)
                }
            )
        except S3ServiceError as e:
            logger.error(
                f"S3 download failed: {str(e)}",
                extra={"deployment_id": str(deployment_id), "error": str(e)}
            )
            await _update_deployment_status(
                deployment_id,
                DeploymentStatus.FAILED,
                error_message=f"S3 download failed: {str(e)}"
            )
            return

        # Assume AWS role
        logger.info(
            f"Assuming role {role_arn}",
            extra={
                "role_arn": role_arn,
                "deployment_id": str(deployment_id)
            }
        )
        creds = await asyncio.to_thread(assume_role, role_arn, external_id)

        # Set environment variables
        env = os.environ.copy()
        env.update({
            'AWS_ACCESS_KEY_ID': creds['AccessKeyId'],
            'AWS_SECRET_ACCESS_KEY': creds['SecretAccessKey'],
            'AWS_SESSION_TOKEN': creds['SessionToken']
        })

        # Terraform init - use centralized executor
        operation_id = str(deployment_id)
        init_result = await asyncio.to_thread(
            terraform_executor.execute_terraform_init,
            working_dir=tmp_dir,
            env=env,
            operation_id=operation_id,
            timeout=300,
        )

        if not init_result['success']:
            error = strip_ansi_codes(init_result['output'])
            logger.error(
                f"Terraform init failed: {error}",
                extra={"deployment_id": str(deployment_id), "error": error}
            )
            await _update_deployment_status(
                deployment_id,
                DeploymentStatus.FAILED,
                error_message=f"Init failed: {error}"
            )
            return

        # Terraform plan - use centralized executor
        plan_result = await asyncio.to_thread(
            terraform_executor.execute_terraform_plan,
            working_dir=tmp_dir,
            env=env,
            operation_id=operation_id,
            timeout=300,
            out_file='tfplan',
        )

        if not plan_result['success']:
            error = strip_ansi_codes(plan_result['output'])
            logger.error(
                f"Terraform plan failed: {error}",
                extra={"deployment_id": str(deployment_id), "error": error}
            )
            await _update_deployment_status(
                deployment_id,
                DeploymentStatus.FAILED,
                error_message=f"Plan failed: {error}"
            )
            return

        # Terraform apply - use centralized executor
        apply_result = await asyncio.to_thread(
            terraform_executor.execute_terraform_apply,
            working_dir=tmp_dir,
            env=env,
            operation_id=operation_id,
            timeout=600,
            plan_file='tfplan',
        )

        if apply_result['success']:
            output = apply_result['output']
            logger.info(
                f"Terraform apply succeeded for deployment {deployment_id}",
                extra={
                    "deployment_id": str(deployment_id),
                    "status": "success"
                }
            )
            
            # Upload terraform.tfstate to S3 for future destroy operations
            tfstate_path = os.path.join(tmp_dir, "terraform.tfstate")
            if os.path.exists(tfstate_path):
                try:
                    logger.info(
                        f"Uploading terraform.tfstate to S3",
                        extra={
                            "deployment_id": str(deployment_id),
                            "s3_prefix": s3_prefix
                        }
                    )
                    await asyncio.to_thread(
                        _upload_tfstate_to_s3,
                        bucket=bucket,
                        s3_prefix=s3_prefix,
                        tfstate_path=tfstate_path,
                    )
                    logger.info(
                        f"Successfully uploaded terraform.tfstate",
                        extra={"deployment_id": str(deployment_id)}
                    )
                except Exception as state_upload_error:
                    logger.error(
                        f"Failed to upload terraform.tfstate: {str(state_upload_error)}",
                        extra={
                            "deployment_id": str(deployment_id),
                            "error": str(state_upload_error)
                        }
                    )
                    # Don't fail the deployment if state upload fails
                    # The deployment was successful, we just couldn't save the state
            
            await _update_deployment_status(
                deployment_id,
                DeploymentStatus.SUCCESS,
                output=output
            )
        else:
            # Apply failed - perform automatic rollback
            error = strip_ansi_codes(apply_result['output'])
            logger.error(
                f"Terraform apply failed: {error}",
                extra={"deployment_id": str(deployment_id), "error": error}
            )
            
            # Check if any resources were created (terraform.tfstate exists and has resources)
            tfstate_path = os.path.join(tmp_dir, "terraform.tfstate")
            should_rollback = False
            
            if os.path.exists(tfstate_path):
                try:
                    import json
                    with open(tfstate_path, 'r') as f:
                        tfstate = json.load(f)
                    
                    # Check if there are any resources in the state
                    resources = tfstate.get('resources', [])
                    if resources:
                        should_rollback = True
                        logger.warning(
                            f"Partial deployment detected: {len(resources)} resources created before failure",
                            extra={
                                "deployment_id": str(deployment_id),
                                "resource_count": len(resources)
                            }
                        )
                except Exception as state_check_error:
                    logger.error(
                        f"Failed to check terraform state: {str(state_check_error)}",
                        extra={"deployment_id": str(deployment_id)}
                    )
            
            # Perform rollback if resources were created
            if should_rollback:
                logger.info(
                    f"Initiating automatic rollback for deployment {deployment_id}",
                    extra={"deployment_id": str(deployment_id)}
                )
                
                await _update_deployment_status(
                    deployment_id,
                    DeploymentStatus.ROLLING_BACK,
                    error_message=f"Apply failed, rolling back: {error}"
                )
                
                # Run terraform destroy to clean up partial resources
                destroy_result_dict = await asyncio.to_thread(
                    terraform_executor.execute_terraform_destroy,
                    working_dir=tmp_dir,
                    env=env,
                    operation_id=operation_id,
                    timeout=600,
                )
                
                if destroy_result_dict['success']:
                    logger.info(
                        f"Rollback successful for deployment {deployment_id}",
                        extra={"deployment_id": str(deployment_id)}
                    )
                    
                    # Upload clean terraform.tfstate to S3 after successful rollback
                    # This prevents stale state from affecting future deployments
                    tfstate_path = os.path.join(tmp_dir, "terraform.tfstate")
                    if os.path.exists(tfstate_path):
                        try:
                            logger.info(
                                f"Uploading clean terraform.tfstate to S3 after rollback",
                                extra={
                                    "deployment_id": str(deployment_id),
                                    "s3_prefix": s3_prefix
                                }
                            )
                            await asyncio.to_thread(
                                _upload_tfstate_to_s3,
                                bucket=bucket,
                                s3_prefix=s3_prefix,
                                tfstate_path=tfstate_path,
                            )
                            logger.info(
                                f"Successfully uploaded clean terraform.tfstate after rollback",
                                extra={"deployment_id": str(deployment_id)}
                            )
                        except Exception as state_upload_error:
                            logger.error(
                                f"Failed to upload clean terraform.tfstate after rollback: {str(state_upload_error)}",
                                extra={
                                    "deployment_id": str(deployment_id),
                                    "error": str(state_upload_error)
                                }
                            )
                            # Don't fail the rollback if state upload fails
                    
                    await _update_deployment_status(
                        deployment_id,
                        DeploymentStatus.ROLLED_BACK,
                        error_message=f"Apply failed and resources were rolled back: {error}"
                    )
                else:
                    rollback_error = strip_ansi_codes(destroy_result_dict['output'])
                    logger.error(
                        f"Rollback failed for deployment {deployment_id}: {rollback_error}",
                        extra={
                            "deployment_id": str(deployment_id),
                            "rollback_error": rollback_error
                        }
                    )
                    await _update_deployment_status(
                        deployment_id,
                        DeploymentStatus.ROLLBACK_FAILED,
                        error_message=f"Apply failed: {error}\n\nRollback also failed: {rollback_error}\n\nWARNING: Partial resources may still exist in AWS!"
                    )
            else:
                # No resources were created, just mark as failed
                logger.info(
                    f"No resources created, skipping rollback",
                    extra={"deployment_id": str(deployment_id)}
                )
                await _update_deployment_status(
                    deployment_id,
                    DeploymentStatus.FAILED,
                    error_message=f"Apply failed: {error}"
                )

    except Exception as e:
        logger.error(
            f"Unexpected error in deployment {deployment_id}: {str(e)}",
            extra={"deployment_id": str(deployment_id), "error": str(e)},
            exc_info=True
        )
        await _update_deployment_status(
            deployment_id,
            DeploymentStatus.FAILED,
            error_message=f"Unexpected error: {str(e)}"
        )

    finally:
        # Cleanup temp directory
        if os.path.exists(tmp_dir):
            logger.info(
                f"Cleaning up {tmp_dir}",
                extra={
                    "tmp_dir": tmp_dir,
                    "deployment_id": str(deployment_id)
                }
            )
            try:
                await asyncio.to_thread(shutil.rmtree, tmp_dir)
            except Exception as cleanup_error:
                logger.error(
                    f"Failed to cleanup {tmp_dir}: {str(cleanup_error)}",
                    extra={
                        "tmp_dir": tmp_dir,
                        "deployment_id": str(deployment_id),
                        "error": str(cleanup_error)
                    }
                )
        
        # Clear output queue
        terraform_executor.clear_output_queue(str(deployment_id))
        
        # Release execution lock
        await lock_manager.release_lock(deployment_id)
        logger.info(
            f"Released execution lock for deployment {deployment_id}",
            extra={"deployment_id": str(deployment_id)}
        )


async def execute_terraform_destroy(
    deployment_id: uuid.UUID,
    role_arn: str,
    external_id: str,
    s3_prefix: str,
):
    """
    Execute Terraform destroy in background task.
    
    Flow:
    1. Acquire execution lock for deployment
    2. Update status to RUNNING
    3. Get deployment details to find terraform_plan_id and s3_prefix
    4. Download Terraform files from S3 to temp directory
    5. Assume AWS role
    6. Run terraform init
    7. Run terraform destroy
    8. Update status to DESTROYED or DESTROY_FAILED
    9. Cleanup temp directory
    10. Release execution lock
    
    Args:
        deployment_id: UUID of the deployment record
        role_arn: AWS IAM role ARN to assume
        external_id: External ID for role assumption
        s3_prefix: S3 prefix containing Terraform files and state
    """
    tmp_dir = get_terraform_temp_dir('deploy', str(deployment_id))
    bucket = os.environ.get("EZBUILT_TERRAFORM_SOURCE_BUCKET") or os.environ.get("TERRAFORM_SOURCE_BUCKET")
    
    # Acquire execution lock
    lock_manager = DeploymentLockManager.get_instance()
    if not await lock_manager.acquire_lock(deployment_id, timeout=0):
        error_msg = "Another operation is already in progress for this deployment"
        logger.warning(
            f"Cannot execute destroy: deployment {deployment_id} already locked",
            extra={"deployment_id": str(deployment_id)}
        )
        await _update_deployment_status(
            deployment_id,
            DeploymentStatus.DESTROY_FAILED,
            error_message=error_msg
        )
        return

    try:
        logger.info(
            f"Starting destroy for deployment {deployment_id}",
            extra={"deployment_id": str(deployment_id)}
        )

        # Update status to RUNNING
        await _update_deployment_status(deployment_id, DeploymentStatus.RUNNING)
        
        if not bucket:
            raise Exception("EZBUILT_TERRAFORM_SOURCE_BUCKET environment variable not set")
        
        # Download files from S3
        logger.info(
            f"Downloading files from s3://{bucket}/{s3_prefix}",
            extra={
                "bucket": bucket,
                "prefix": s3_prefix,
                "deployment_id": str(deployment_id)
            }
        )
        try:
            downloaded_files = await asyncio.to_thread(
                download_prefix_to_tmp,
                bucket,
                s3_prefix,
                tmp_dir,
            )
            logger.info(
                f"Downloaded {len(downloaded_files)} files to {tmp_dir}",
                extra={
                    "file_count": len(downloaded_files),
                    "tmp_dir": tmp_dir,
                    "deployment_id": str(deployment_id)
                }
            )
        except S3ServiceError as e:
            logger.error(
                f"S3 download failed: {str(e)}",
                extra={"deployment_id": str(deployment_id), "error": str(e)}
            )
            await _update_deployment_status(
                deployment_id,
                DeploymentStatus.DESTROY_FAILED,
                error_message=f"S3 download failed: {str(e)}"
            )
            return

        # Assume AWS role
        logger.info(
            f"Assuming role {role_arn}",
            extra={
                "role_arn": role_arn,
                "deployment_id": str(deployment_id)
            }
        )
        creds = await asyncio.to_thread(assume_role, role_arn, external_id)

        # Set environment variables
        env = os.environ.copy()
        env.update({
            'AWS_ACCESS_KEY_ID': creds['AccessKeyId'],
            'AWS_SECRET_ACCESS_KEY': creds['SecretAccessKey'],
            'AWS_SESSION_TOKEN': creds['SessionToken']
        })
        
        # Terraform init - use centralized executor
        operation_id = str(deployment_id)
        init_result = await asyncio.to_thread(
            terraform_executor.execute_terraform_init,
            working_dir=tmp_dir,
            env=env,
            operation_id=operation_id,
            timeout=300,
        )

        if not init_result['success']:
            error = strip_ansi_codes(init_result['output'])
            logger.error(
                f"Terraform init failed: {error}",
                extra={"deployment_id": str(deployment_id), "error": error}
            )
            await _update_deployment_status(
                deployment_id,
                DeploymentStatus.DESTROY_FAILED,
                error_message=f"Init failed: {error}"
            )
            return

        # Terraform destroy - use centralized executor
        destroy_result = await asyncio.to_thread(
            terraform_executor.execute_terraform_destroy,
            working_dir=tmp_dir,
            env=env,
            operation_id=operation_id,
            timeout=600,
        )

        if destroy_result['success']:
            output = destroy_result['output']
            logger.info(
                f"Terraform destroy succeeded for deployment {deployment_id}",
                extra={
                    "deployment_id": str(deployment_id),
                    "status": "destroyed"
                }
            )
            await _update_deployment_status(
                deployment_id,
                DeploymentStatus.DESTROYED,
                output=output
            )
        else:
            error = strip_ansi_codes(destroy_result['output'])
            logger.error(
                f"Terraform destroy failed: {error}",
                extra={"deployment_id": str(deployment_id), "error": error}
            )
            await _update_deployment_status(
                deployment_id,
                DeploymentStatus.DESTROY_FAILED,
                error_message=f"Destroy failed: {error}"
            )

    except Exception as e:
        logger.error(
            f"Unexpected error in destroy {deployment_id}: {str(e)}",
            extra={"deployment_id": str(deployment_id), "error": str(e)},
            exc_info=True
        )
        await _update_deployment_status(
            deployment_id,
            DeploymentStatus.DESTROY_FAILED,
            error_message=f"Unexpected error: {str(e)}"
        )

    finally:
        # Cleanup temp directory
        if os.path.exists(tmp_dir):
            logger.info(
                f"Cleaning up {tmp_dir}",
                extra={
                    "tmp_dir": tmp_dir,
                    "deployment_id": str(deployment_id)
                }
            )
            try:
                await asyncio.to_thread(shutil.rmtree, tmp_dir)
            except Exception as cleanup_error:
                logger.error(
                    f"Failed to cleanup {tmp_dir}: {str(cleanup_error)}",
                    extra={
                        "tmp_dir": tmp_dir,
                        "deployment_id": str(deployment_id),
                        "error": str(cleanup_error)
                    }
                )
        
        # Clear output queue
        terraform_executor.clear_output_queue(str(deployment_id))
        
        # Release execution lock
        await lock_manager.release_lock(deployment_id)
        logger.info(
            f"Released execution lock for deployment {deployment_id}",
            extra={"deployment_id": str(deployment_id)}
        )
