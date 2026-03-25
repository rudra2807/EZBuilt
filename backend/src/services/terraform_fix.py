"""
Service for automatically fixing Terraform validation errors using LLM.
"""
import os
import logging
from typing import Dict, Optional
from src.services.structure_requirements import _invoke_bedrock_stream, _parse_json_with_fallback

logger = logging.getLogger(__name__)


def fix_terraform_validation_errors(
    terraform_files: Dict[str, str],
    validation_errors: str,
    structured_requirements: str,
    max_retries: int = 2
) -> Dict[str, str]:
    """
    Use LLM to fix Terraform validation errors.
    
    Args:
        terraform_files: Dict of filename -> content (e.g., {'main.tf': '...', 'variables.tf': '...'})
        validation_errors: Error output from terraform validate
        structured_requirements: Original structured requirements JSON
        max_retries: Maximum number of fix attempts
        
    Returns:
        Dict of fixed terraform files
        
    Raises:
        Exception: If unable to fix after max_retries
    """
    logger.info(f"[terraform_fix] Attempting to fix validation errors (max {max_retries} retries)")
    logger.info(f"[terraform_fix] Validation errors:\n{validation_errors}")
    
    # Build the fix prompt
    system_prompt = """You are a Terraform expert that fixes validation errors.

You will receive:
1. The original structured requirements (what the user wanted)
2. The generated Terraform files that have validation errors
3. The exact validation error messages from terraform validate

Your job is to:
1. Analyze the validation errors carefully
2. Identify which file(s) and line(s) have issues
3. Fix ONLY the specific errors mentioned
4. Preserve all other code unchanged
5. Return the corrected files in the same JSON format

CRITICAL RULES:
- Fix ONLY the specific errors mentioned in the validation output
- Do NOT change unrelated code
- Do NOT add new features or resources
- Maintain the same structure and naming conventions
- Return valid JSON with the same keys as the input

Common Terraform errors and fixes:
- "Unsupported argument": Remove or rename the invalid argument
  * CRITICAL: For aws_db_instance, "name" is deprecated - use "db_name" instead
  * Example: Change `name = "appdb"` to `db_name = "appdb"`
- "Missing required argument": Add the required argument with appropriate value
- "Deprecated argument": Replace with the current equivalent
- "Invalid resource type": Fix the resource type name
- "Reference to undeclared resource": Ensure resource exists or fix the reference
- "Duplicate resource": Remove or rename duplicate resources
"""

    # Build the user message with context
    user_message = f"""# ORIGINAL REQUIREMENTS

{structured_requirements}

# GENERATED TERRAFORM FILES (WITH ERRORS)

"""
    
    for filename, content in terraform_files.items():
        user_message += f"## {filename}\n\n```hcl\n{content}\n```\n\n"
    
    user_message += f"""# VALIDATION ERRORS

```
{validation_errors}
```

# YOUR TASK

Fix the validation errors in the Terraform files above. Return ONLY a JSON object with this structure:

{{
    "files": {{
        "main.tf": "corrected main.tf content",
        "variables.tf": "corrected variables.tf content",
        "outputs.tf": "corrected outputs.tf content"
    }},
    "fixes_applied": [
        "Description of fix 1",
        "Description of fix 2"
    ]
}}

Return ONLY the JSON object, no markdown formatting, no explanations outside the JSON.
"""

    try:
        # Call LLM to fix the errors
        logger.info("[terraform_fix] Calling Bedrock to fix errors...")
        response_str = _invoke_bedrock_stream(system_prompt, user_message)
        
        logger.info(f"[terraform_fix] Received fix response (length: {len(response_str)} chars)")
        
        # Parse the response
        fixed_output = _parse_json_with_fallback(response_str, "terraform_fix")
        
        if 'files' not in fixed_output:
            raise Exception("LLM response missing 'files' key")
        
        fixed_files = fixed_output['files']
        fixes_applied = fixed_output.get('fixes_applied', [])
        
        logger.info(f"[terraform_fix] Fixes applied: {fixes_applied}")
        logger.info(f"[terraform_fix] Fixed {len(fixed_files)} files")
        
        # Validate that we got all expected files
        for filename in terraform_files.keys():
            if filename not in fixed_files:
                logger.warning(f"[terraform_fix] Missing file in fix response: {filename}, using original")
                fixed_files[filename] = terraform_files[filename]
        
        return fixed_files
    
    except Exception as e:
        logger.error(f"[terraform_fix] Failed to fix errors: {str(e)}")
        raise Exception(f"Failed to fix Terraform validation errors: {str(e)}")


def extract_file_from_error(error_message: str) -> Optional[str]:
    """
    Extract the filename from a Terraform validation error message.
    
    Args:
        error_message: Error message from terraform validate
        
    Returns:
        Filename if found, None otherwise
        
    Examples:
        "on main.tf line 321" -> "main.tf"
        "in variables.tf" -> "variables.tf"
    """
    import re
    
    # Common patterns in Terraform error messages
    patterns = [
        r'on\s+(\S+\.tf)\s+line',  # "on main.tf line 123"
        r'in\s+(\S+\.tf)',          # "in variables.tf"
        r'file\s+(\S+\.tf)',        # "file main.tf"
        r'(\S+\.tf):',              # "main.tf:"
    ]
    
    for pattern in patterns:
        match = re.search(pattern, error_message, re.IGNORECASE)
        if match:
            return match.group(1)
    
    return None
