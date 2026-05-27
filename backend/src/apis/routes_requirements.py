from datetime import datetime
from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.ext.asyncio import AsyncSession
import os
import logging

from src.services.terraform_exec import validate_terraform_from_s3, validate_terraform
from src.services.structure_requirements import generate_terraform_code, structure_requirements
from src.services.terraform_store import get_terraform_plan_from_db
from src.services.s3_service import upload_terraform_files, S3ServiceError
from src.services.terraform_fix import fix_terraform_validation_errors
from src.database.connection import get_db
from src.database.repositories import TerraformPlanRepository
from src.utilities.schemas import UpdateTerraformRequest, UserRequirements, ValidationResult

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["requirements"])

@router.post("/structure-requirements")
async def structure_requirements_endpoint(
    request: UserRequirements,
    db: AsyncSession = Depends(get_db)
):
    """
    Structure natural language requirements into JSON, generate Terraform code,
    upload to S3, validate, and store metadata in database.
    
    Flow:
    1. Structure requirements (existing)
    2. Generate Terraform code (existing)
    3. Create DB record with status='generating'
    4. Commit to get plan_id
    5. Compute s3_prefix = f"{user_id}/{plan_id}/v1/"
    6. Upload to S3: {"main.tf": tf_code}
    7. Update plan.s3_prefix in database
    8. Validate using S3 download
    9. Update DB with validation results
    10. Set status='generated' or 'failed'
    11. Return terraform_id
    """
    logger.info("structure-requirements: user=%s requirements_len=%d", request.user_id, len(request.requirements))

    plan_id = None
    repo = TerraformPlanRepository(db)

    try:
        structured_json = structure_requirements(request.requirements)
        terraform_output = generate_terraform_code(structured_json)

        tf_files = terraform_output.get('files', {})
        if not tf_files:
            raise HTTPException(status_code=500, detail="No Terraform files generated")

        plan = await repo.create_plan(
            user_id=request.user_id,
            original_requirements=request.requirements,
            structured_requirements=structured_json,
            s3_prefix=""
        )
        plan_id = str(plan.id)
        logger.info("Created plan %s", plan_id)

        s3_prefix = f"{request.user_id}/{plan_id}/v1/"
        bucket = os.environ.get("EZBUILT_TERRAFORM_SOURCE_BUCKET")
        
        if not bucket:
            error_msg = "EZBUILT_TERRAFORM_SOURCE_BUCKET environment variable not set"
            logger.error(error_msg)
            await repo.update_plan_status(
                plan_id=plan.id,
                status='failed',
                validation_output=error_msg
            )
            raise HTTPException(status_code=500, detail=error_msg)
        
        try:
            upload_terraform_files(bucket=bucket, prefix=s3_prefix, files=tf_files)
            logger.info("Uploaded %d files to s3://%s/%s", len(tf_files), bucket, s3_prefix)
            await repo.update_plan_status(plan_id=plan.id, status='generating', s3_prefix=s3_prefix)
        except S3ServiceError as e:
            error_msg = f"S3 upload failed: {str(e)}"
            logger.error(error_msg)
            await repo.update_plan_status(plan_id=plan.id, status='failed', validation_output=error_msg)
            raise HTTPException(status_code=500, detail=error_msg)

        max_fix_attempts = 2
        validation = None

        for attempt in range(max_fix_attempts + 1):
            try:
                validation = validate_terraform_from_s3(bucket=bucket, s3_prefix=s3_prefix, plan_id=plan_id)
                logger.info("Validation attempt %d: valid=%s", attempt + 1, validation.valid)

                if validation.valid:
                    break

                if attempt < max_fix_attempts:
                    logger.info("Validation failed (attempt %d), requesting LLM fix...", attempt + 1)
                    try:
                        fixed_files = fix_terraform_validation_errors(
                            terraform_files=tf_files,
                            validation_errors=validation.errors,
                            structured_requirements=structured_json,
                            max_retries=1
                        )
                        tf_files = fixed_files
                        s3_prefix = f"{request.user_id}/{plan_id}/v{attempt + 2}/"
                        upload_terraform_files(bucket=bucket, prefix=s3_prefix, files=fixed_files)
                        await repo.update_plan_status(plan_id=plan.id, status='generating', s3_prefix=s3_prefix)
                        logger.info("Fixed files uploaded to %s, retrying validation...", s3_prefix)
                    except Exception as fix_error:
                        logger.warning("LLM fix failed: %s", fix_error)
                        break
                else:
                    logger.info("Validation failed after %d attempts", max_fix_attempts + 1)
                    break

            except Exception as e:
                error_msg = f"Validation attempt {attempt + 1} failed: {str(e)}"
                logger.error(error_msg)
                if attempt >= max_fix_attempts:
                    await repo.update_plan_status(plan_id=plan.id, status='failed', validation_output=error_msg)
                    raise HTTPException(status_code=500, detail=error_msg)

        if validation:
            await repo.update_plan_status(
                plan_id=plan.id, status='generated',
                validation_passed=validation.valid, validation_output=validation.errors
            )
            logger.info("Plan %s finalized: valid=%s", plan_id, validation.valid)
        else:
            error_msg = "Validation failed: No validation result available"
            await repo.update_plan_status(plan_id=plan.id, status='failed', validation_output=error_msg)
            raise HTTPException(status_code=500, detail=error_msg)

        return {
            "terraform_id": plan_id,
            "status": "success",
            "validation": validation,
            "structured_requirements": structured_json,
        }

    except HTTPException:
        raise
    except Exception as e:
        error_msg = f"Error processing requirements: {str(e)}"
        logger.error(error_msg)
        if plan_id:
            try:
                await repo.update_plan_status(plan_id=plan.id, status='failed', validation_output=error_msg)
            except Exception as db_error:
                logger.error("Failed to update plan status: %s", db_error)
        raise HTTPException(status_code=500, detail=error_msg)

@router.post("/update-terraform")
async def update_terraform_endpoint(
    request: UpdateTerraformRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    Update an existing terraform configuration and revalidate it.
    
    Flow:
    1. Get existing plan from database
    2. Download ALL .tf files from S3 (from s3_prefix)
    3. Replace the edited file (main.tf) with user's changes
    4. Validate all files together
    5. Update database with validation results
    """
    logger.info("update-terraform: id=%s user=%s", request.terraform_id, request.user_id)

    try:
        repo = TerraformPlanRepository(db)

        tf_record = await get_terraform_plan_from_db(request.terraform_id, db)
        if not tf_record:
            raise HTTPException(status_code=404, detail="Terraform code not found")

        if tf_record["user_id"] != request.user_id:
            raise HTTPException(status_code=403, detail="Not authorized to update this terraform config")

        s3_prefix = tf_record.get("s3_prefix")
        if not s3_prefix:
            logger.warning("No s3_prefix for plan %s — validating edited file only", request.terraform_id)
            validation_result = validate_terraform(
                request.code, tf_record.get("deploymentId") or request.terraform_id
            )
        else:
            bucket = os.environ.get("EZBUILT_TERRAFORM_SOURCE_BUCKET")
            if not bucket:
                raise HTTPException(status_code=500, detail="EZBUILT_TERRAFORM_SOURCE_BUCKET not configured")

            try:
                from src.services.s3_service import download_prefix_to_tmp, S3ServiceError
                import tempfile, shutil, subprocess
                from src.utilities.text_utils import strip_ansi_codes

                tmp_dir = tempfile.mkdtemp(prefix=f"validate_{request.terraform_id}_")
                try:
                    downloaded_files = download_prefix_to_tmp(bucket, s3_prefix, tmp_dir)
                    logger.debug("Downloaded %d files from S3 for re-validation", len(downloaded_files))

                    with open(os.path.join(tmp_dir, "main.tf"), 'w', encoding='utf-8') as f:
                        f.write(request.code)

                    init_result = subprocess.run(
                        ['terraform', 'init', '-backend=false'],
                        cwd=tmp_dir, capture_output=True, text=True
                    )
                    if init_result.returncode != 0:
                        validation_result = ValidationResult(
                            valid=False,
                            errors=strip_ansi_codes(init_result.stderr or init_result.stdout)
                        )
                    else:
                        val_result = subprocess.run(
                            ['terraform', 'validate'],
                            cwd=tmp_dir, capture_output=True, text=True
                        )
                        validation_result = ValidationResult(
                            valid=val_result.returncode == 0,
                            errors=None if val_result.returncode == 0
                            else strip_ansi_codes(val_result.stderr or val_result.stdout)
                        )
                finally:
                    if os.path.exists(tmp_dir):
                        shutil.rmtree(tmp_dir)

            except S3ServiceError as e:
                error_msg = f"Failed to download files from S3: {str(e)}"
                logger.error(error_msg)
                raise HTTPException(status_code=500, detail=error_msg)

        import uuid
        plan_id = uuid.UUID(request.terraform_id)
        await repo.update_plan_status(
            plan_id=plan_id, status='generated',
            validation_passed=validation_result.valid,
            validation_output=validation_result.errors
        )

        logger.info("Updated plan %s: valid=%s", request.terraform_id, validation_result.valid)
        return {"status": "success", "validation": validation_result}

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Error in update-terraform: %s", e)
        raise HTTPException(status_code=500, detail=f"Error updating terraform: {str(e)}")
