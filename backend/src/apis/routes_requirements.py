from datetime import datetime
from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.ext.asyncio import AsyncSession
import os
import logging

from src.services.deployment_service import validate_terraform_from_s3
from src.services.terraform_exec import validate_terraform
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
    print(f"[API] Received structure-requirements request from user: {request.user_id}")
    print(f"[API] Requirements length: {len(request.requirements)} chars")
    
    plan_id = None
    repo = TerraformPlanRepository(db)
    
    try:
        # Step 1: Structure requirements
        print("[API] Step 1: Structuring requirements...")
        structured_json = structure_requirements(request.requirements)
        print(f"[API] Step 1 complete. Structured JSON length: {len(structured_json)}")
        
        # Step 2: Generate Terraform code
        print("[API] Step 2: Generating Terraform code...")
        terraform_output = generate_terraform_code(structured_json)
        print(f"[API] Step 2 complete. Generated {len(terraform_output.get('files', {}))} files")
        
        # Extract files from the output
        tf_files = terraform_output.get('files', {})
        if not tf_files:
            raise HTTPException(status_code=500, detail="No Terraform files generated")
        
        # Step 3-4: Create DB record with status='generating' and commit to get plan_id
        print("[API] Step 3: Creating database record...")
        plan = await repo.create_plan(
            user_id=request.user_id,
            original_requirements=request.requirements,
            structured_requirements=structured_json,
            s3_prefix=""  # Will be set after S3 upload
        )
        plan_id = str(plan.id)
        print(f"[API] Step 3 complete. Plan ID: {plan_id}")
        
        # Step 5: Compute S3 prefix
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
        
        # Step 6-7: Upload to S3 and update s3_prefix
        print(f"[API] Step 4: Uploading to S3 bucket {bucket} with prefix {s3_prefix}...")
        try:
            upload_terraform_files(
                bucket=bucket,
                prefix=s3_prefix,
                files=tf_files  # Upload all generated files
            )
            print(f"[API] Step 4 complete. {len(tf_files)} files uploaded to S3")
            
            # Update s3_prefix in database
            await repo.update_plan_status(
                plan_id=plan.id,
                status='generating',
                s3_prefix=s3_prefix
            )
            print(f"[API] Updated s3_prefix in database: {s3_prefix}")
            
        except S3ServiceError as e:
            error_msg = f"S3 upload failed: {str(e)}"
            logger.error(error_msg)
            await repo.update_plan_status(
                plan_id=plan.id,
                status='failed',
                validation_output=error_msg
            )
            raise HTTPException(status_code=500, detail=error_msg)
        
        # Step 8: Validate using S3 download (with retry logic)
        print(f"[API] Step 5: Validating Terraform from S3...")
        
        max_fix_attempts = 2  # Maximum number of times to try fixing validation errors
        validation = None
        
        for attempt in range(max_fix_attempts + 1):  # +1 for initial attempt
            try:
                validation = validate_terraform_from_s3(
                    bucket=bucket,
                    s3_prefix=s3_prefix,
                    plan_id=plan_id
                )
                print(f"[API] Validation attempt {attempt + 1}: valid={validation.valid}")
                
                # If validation passed, break out of retry loop
                if validation.valid:
                    print(f"[API] Validation successful on attempt {attempt + 1}")
                    break
                
                # If validation failed and we have retries left, try to fix
                if attempt < max_fix_attempts:
                    print(f"[API] Validation failed on attempt {attempt + 1}, attempting to fix errors...")
                    print(f"[API] Validation errors:\n{validation.errors}")
                    
                    try:
                        # Use LLM to fix the validation errors
                        fixed_files = fix_terraform_validation_errors(
                            terraform_files=tf_files,
                            validation_errors=validation.errors,
                            structured_requirements=structured_json,
                            max_retries=1
                        )
                        
                        print(f"[API] LLM generated fixes, re-uploading to S3...")
                        
                        # Update tf_files with fixed versions
                        tf_files = fixed_files
                        
                        # Re-upload fixed files to S3 (increment version)
                        new_version = attempt + 2  # v1 was initial, v2 is first fix, etc.
                        s3_prefix = f"{request.user_id}/{plan_id}/v{new_version}/"
                        
                        upload_terraform_files(
                            bucket=bucket,
                            prefix=s3_prefix,
                            files=fixed_files
                        )
                        
                        # Update s3_prefix in database
                        await repo.update_plan_status(
                            plan_id=plan.id,
                            status='generating',
                            s3_prefix=s3_prefix
                        )
                        
                        print(f"[API] Fixed files uploaded to {s3_prefix}, retrying validation...")
                        
                    except Exception as fix_error:
                        print(f"[API] Failed to fix validation errors: {str(fix_error)}")
                        # If fixing fails, break and use the last validation result
                        break
                else:
                    # No more retries left
                    print(f"[API] Validation failed after {max_fix_attempts + 1} attempts")
                    break
                    
            except Exception as e:
                error_msg = f"Validation attempt {attempt + 1} failed: {str(e)}"
                logger.error(error_msg)
                
                # If this was the last attempt, raise the error
                if attempt >= max_fix_attempts:
                    await repo.update_plan_status(
                        plan_id=plan.id,
                        status='failed',
                        validation_output=error_msg
                    )
                    raise HTTPException(status_code=500, detail=error_msg)
                
                # Otherwise, continue to next attempt
                print(f"[API] Will retry validation (attempt {attempt + 2}/{max_fix_attempts + 1})...")
        
        # After all attempts, update status based on final validation result
        if validation:
            await repo.update_plan_status(
                plan_id=plan.id,
                status='generated',
                validation_passed=validation.valid,
                validation_output=validation.errors
            )
            print(f"[API] Updated plan status to 'generated' (valid={validation.valid})")
        else:
            error_msg = "Validation failed: No validation result available"
            await repo.update_plan_status(
                plan_id=plan.id,
                status='failed',
                validation_output=error_msg
            )
            raise HTTPException(status_code=500, detail=error_msg)
        
        # Step 11: Return response
        print("[API] All steps complete! Returning response.")
        return {
            "terraform_id": plan_id,
            "status": "success",
            "validation": validation,
            "structured_requirements": structured_json,
        }
    
    except HTTPException:
        # Re-raise HTTP exceptions as-is
        raise
    except Exception as e:
        error_msg = f"Error processing requirements: {str(e)}"
        print(f"[API] ERROR in structure-requirements: {error_msg}")
        logger.error(error_msg)
        
        # Update database status if we have a plan_id
        if plan_id:
            try:
                await repo.update_plan_status(
                    plan_id=plan.id,
                    status='failed',
                    validation_output=error_msg
                )
            except Exception as db_error:
                logger.error(f"Failed to update plan status: {str(db_error)}")
        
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
    print(f"[API] Received update-terraform request for terraform_id: {request.terraform_id}")
    
    try:
        repo = TerraformPlanRepository(db)
        
        # Get existing record from database
        tf_record = await get_terraform_plan_from_db(request.terraform_id, db)
        if not tf_record:
            raise HTTPException(status_code=404, detail="Terraform code not found")
        
        # Ownership check
        if tf_record["user_id"] != request.user_id:
            raise HTTPException(status_code=403, detail="Not authorized to update this terraform config")
        
        # Get S3 location of original files
        s3_prefix = tf_record.get("s3_prefix")
        if not s3_prefix:
            # Fallback: validate just the edited code (old behavior)
            print("[API] WARNING: No s3_prefix found, validating only edited file")
            validation_result = validate_terraform(
                request.code, tf_record.get("deploymentId") or request.terraform_id
            )
        else:
            # Download all files from S3
            print(f"[API] Downloading all files from S3: {s3_prefix}")
            bucket = os.environ.get("EZBUILT_TERRAFORM_SOURCE_BUCKET")
            
            if not bucket:
                raise HTTPException(status_code=500, detail="EZBUILT_TERRAFORM_SOURCE_BUCKET not configured")
            
            try:
                from src.services.s3_service import download_prefix_to_tmp, S3ServiceError
                import tempfile
                import shutil
                
                # Create temporary directory for validation
                tmp_dir = tempfile.mkdtemp(prefix=f"validate_{request.terraform_id}_")
                
                try:
                    # Download all files from S3
                    downloaded_files = download_prefix_to_tmp(bucket, s3_prefix, tmp_dir)
                    print(f"[API] Downloaded {len(downloaded_files)} files from S3")
                    
                    # Replace main.tf with edited content
                    main_tf_path = os.path.join(tmp_dir, "main.tf")
                    with open(main_tf_path, 'w', encoding='utf-8') as f:
                        f.write(request.code)
                    print(f"[API] Replaced main.tf with edited content")
                    
                    # Run terraform init
                    import subprocess
                    from src.utilities.text_utils import strip_ansi_codes
                    
                    print(f"[API] Running terraform init in {tmp_dir}")
                    init_result = subprocess.run(
                        ['terraform', 'init', '-backend=false'],
                        cwd=tmp_dir,
                        capture_output=True,
                        text=True
                    )
                    
                    if init_result.returncode != 0:
                        validation_result = ValidationResult(
                            valid=False,
                            errors=strip_ansi_codes(init_result.stderr or init_result.stdout)
                        )
                    else:
                        # Run terraform validate
                        print(f"[API] Running terraform validate in {tmp_dir}")
                        validate_result = subprocess.run(
                            ['terraform', 'validate'],
                            cwd=tmp_dir,
                            capture_output=True,
                            text=True
                        )
                        
                        if validate_result.returncode != 0:
                            validation_result = ValidationResult(
                                valid=False,
                                errors=strip_ansi_codes(validate_result.stderr or validate_result.stdout)
                            )
                        else:
                            validation_result = ValidationResult(valid=True, errors=None)
                    
                finally:
                    # Clean up temporary directory
                    if os.path.exists(tmp_dir):
                        shutil.rmtree(tmp_dir)
                        print(f"[API] Cleaned up temporary directory: {tmp_dir}")
                
            except S3ServiceError as e:
                error_msg = f"Failed to download files from S3: {str(e)}"
                logger.error(error_msg)
                raise HTTPException(status_code=500, detail=error_msg)
        
        # Update validation results in database
        import uuid
        plan_id = uuid.UUID(request.terraform_id)
        await repo.update_plan_status(
            plan_id=plan_id,
            status='generated',
            validation_passed=validation_result.valid,
            validation_output=validation_result.errors
        )

        print(f"[API] Successfully updated terraform_id: {request.terraform_id}, valid={validation_result.valid}")
        return {
            "status": "success",
            "validation": validation_result,
        }
    
    except HTTPException:
        raise
    except Exception as e:
        print(f"[API] ERROR in update-terraform: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error updating terraform: {str(e)}")
