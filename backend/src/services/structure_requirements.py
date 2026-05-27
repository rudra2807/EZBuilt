import os
import json
import re
import logging
import boto3
from botocore.exceptions import ClientError
from model_instructions.generate_terraform_instruction import instruction_set
from dotenv import load_dotenv

# Load environment variables at module level
load_dotenv(".env.local")

logger = logging.getLogger(__name__)

# Bedrock config: region and model from env, with defaults
BEDROCK_REGION = os.environ.get("BEDROCK_REGION") or os.environ.get("AWS_REGION") or "us-east-1"
BEDROCK_MODEL_ID = os.environ.get("BEDROCK_MODEL_ID") or "anthropic.claude-3-5-sonnet-v2:0"
logger.debug("Bedrock model: %s", BEDROCK_MODEL_ID)


def _get_bedrock_client():
    """Return a Bedrock Runtime client using configured region and default credential chain."""
    return boto3.client("bedrock-runtime", region_name=BEDROCK_REGION)


def _invoke_bedrock_stream(system_text: str, user_text: str, max_retries: int = 3) -> str:
    """
    Call Bedrock Converse streaming API with system + user message; return accumulated text.
    Includes retry logic for transient errors.
    
    Args:
        system_text: System prompt
        user_text: User message
        max_retries: Maximum number of retry attempts
        
    Returns:
        Accumulated response text
        
    Raises:
        Exception: If all retries fail
    """
    import time
    
    client = _get_bedrock_client()
    
    for attempt in range(max_retries):
        try:
            response = client.converse_stream(
                modelId=BEDROCK_MODEL_ID,
                inferenceConfig={
                    "temperature": 0.1,
                    "maxTokens": 8192  # Increased for complex multi-service infrastructure
                },
                messages=[
                    {
                        "role": "user",
                        "content": [{"text": user_text}],
                    }
                ],
                system=[{"text": system_text}],
            )
            
            out = []
            chunk_count = 0
            total_chars = 0
            for chunk in response.get("stream", []):
                if "contentBlockDelta" in chunk:
                    delta = chunk["contentBlockDelta"].get("delta", {})
                    text = delta.get("text") or ""
                    if text:
                        out.append(text)
                        chunk_count += 1
                        total_chars += len(text)
                
                if "messageStop" in chunk:
                    stop_reason = chunk.get("messageStop", {}).get("stopReason", "unknown")
                    if stop_reason == "max_tokens":
                        logger.warning("Bedrock response truncated due to max_tokens limit")
                    else:
                        logger.debug("Bedrock message stopped: reason=%s", stop_reason)

            result = "".join(out)
            logger.debug("Bedrock response: %d chunks, %d chars", chunk_count, len(result))

            if not result.strip().endswith('}'):
                logger.warning("Bedrock response may be incomplete (tail: %r)", result[-50:])
            
            # Validate we got a non-empty response
            if not result or len(result.strip()) < 10:
                raise Exception("Bedrock returned empty or too short response")
            
            return result
            
        except ClientError as e:
            error_code = e.response.get('Error', {}).get('Code', 'Unknown')
            error_message = e.response.get('Error', {}).get('Message', str(e))
            
            # Check if error is retryable
            retryable_errors = [
                'ThrottlingException',
                'ServiceUnavailableException',
                'InternalServerException',
                'TooManyRequestsException'
            ]
            
            if error_code in retryable_errors and attempt < max_retries - 1:
                wait_time = min(30.0, (2 ** attempt) + (0.1 * attempt))
                logger.warning(
                    "Bedrock retryable error %s (attempt %d/%d), retrying in %.1fs",
                    error_code, attempt + 1, max_retries, wait_time,
                )
                time.sleep(wait_time)
                continue
            else:
                raise Exception(f"Bedrock API error ({error_code}): {error_message}")

        except Exception as e:
            if attempt < max_retries - 1:
                wait_time = min(30.0, (2 ** attempt) + (0.1 * attempt))
                logger.warning(
                    "Bedrock error on attempt %d/%d: %s, retrying in %.1fs",
                    attempt + 1, max_retries, e, wait_time,
                )
                time.sleep(wait_time)
                continue
            else:
                raise
    
    raise Exception(f"Failed after {max_retries} attempts")


def _load_text_file(file_name: str) -> str:
    """Load a text file from model_instructions (path relative to backend root via __file__)."""
    base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    path = os.path.join(base_dir, "model_instructions", file_name)
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def _load_json_file(file_name: str) -> dict:
    base_dir = os.path.dirname(__file__)
    utilities_dir = os.path.join(base_dir, "..", "utilities")
    path = os.path.join(utilities_dir, f"{file_name}.json")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def structure_requirements_instructions():
    return _load_text_file("structure_requirements_instructions")


def structure_requirements(requirements: str) -> str:
    """Structure natural language requirements into JSON using Bedrock"""
    logger.info("Structuring requirements (%d chars)", len(requirements))

    try:
        model_instructions = structure_requirements_instructions()
        reqs = _invoke_bedrock_stream(model_instructions, requirements)

        try:
            structured_json = _parse_json_with_fallback(reqs, "structured_requirements")

            if 'project_metadata' not in structured_json:
                raise Exception("Response missing 'project_metadata' key")
            if 'components' not in structured_json:
                raise Exception("Response missing 'components' key")

            logger.info("Requirements structured successfully (%d chars)", len(reqs))
            return json.dumps(structured_json)

        except Exception as parse_error:
            logger.warning("Failed to parse structured requirements as JSON: %s — returning raw", parse_error)
            return reqs

    except ClientError as e:
        logger.error("Bedrock ClientError structuring requirements: %s", e)
        raise Exception(f"Error structuring requirements: {str(e)}")
    except Exception as e:
        logger.error("Error structuring requirements: %s", e)
        raise Exception(f"Error structuring requirements: {str(e)}")



def _fix_literal_newlines_in_json(json_str: str) -> str:
    """
    Fix literal newlines inside JSON string values.
    
    This is the most common issue with LLM-generated JSON containing code.
    The LLM outputs literal newlines instead of escaped \\n.
    
    Strategy: Properly escape special characters in string values.
    """
    # Simple but effective approach: if we see a pattern like:
    # "key": "value
    # more value"
    # We need to convert it to:
    # "key": "value\\nmore value"
    
    result = []
    in_string = False
    escape_next = False
    i = 0
    
    while i < len(json_str):
        char = json_str[i]
        
        if escape_next:
            # Already escaped, keep as-is
            result.append(char)
            escape_next = False
        elif char == '\\':
            # Start of escape sequence
            result.append(char)
            escape_next = True
        elif char == '"':
            # Toggle string state
            result.append(char)
            in_string = not in_string
        elif in_string:
            # Inside a string value
            if char == '\n':
                # Replace literal newline with escaped version
                result.append('\\n')
            elif char == '\r':
                # Replace literal carriage return with escaped version
                result.append('\\r')
            elif char == '\t':
                # Replace literal tab with escaped version
                result.append('\\t')
            else:
                result.append(char)
        else:
            # Outside string, keep as-is
            result.append(char)
        
        i += 1
    
    return ''.join(result)




def _parse_json_with_fallback(json_str: str, context: str = "") -> dict:
    """
    Try multiple strategies to parse JSON, handling literal newlines from LLM responses.
    
    Args:
        json_str: JSON string to parse
        context: Context string for error messages (e.g., "terraform_code")
        
    Returns:
        Parsed JSON dict
        
    Raises:
        Exception: If all parsing strategies fail
    """
    # Strategy 1: Direct parse (works if LLM properly escaped everything)
    try:
        return json.loads(json_str)
    except json.JSONDecodeError as e1:
        logger.debug("JSON strategy 1 (direct) failed: %s", e1)

    try:
        import ast
        result = ast.literal_eval(json_str)
        if isinstance(result, dict):
            return result
    except Exception as e2:
        logger.debug("JSON strategy 2 (ast.literal_eval) failed: %s", e2)

    try:
        start = json_str.find('{')
        end = json_str.rfind('}')
        if start != -1 and end != -1 and end > start:
            extracted = json_str[start:end+1]
            return json.loads(extracted)
    except json.JSONDecodeError as e3:
        logger.debug("JSON strategy 3 (extract) failed: %s", e3)

    try:
        import demjson3
        return demjson3.decode(json_str)
    except ImportError:
        pass
    except Exception as e4:
        logger.debug("JSON strategy 4 (demjson3) failed: %s", e4)
    
    # All strategies failed - provide detailed error
    try:
        json.loads(json_str)
    except json.JSONDecodeError as final_error:
        error_line = final_error.lineno
        error_col = final_error.colno
        
        # Show context around error
        lines = json_str.split('\n')
        context_lines = []
        start_line = max(0, error_line - 3)
        end_line = min(len(lines), error_line + 2)
        
        for i in range(start_line, end_line):
            prefix = ">>> " if i == error_line - 1 else "    "
            context_lines.append(f"{prefix}{i+1}: {lines[i]}")
        
        context_str = "\n".join(context_lines)
        
        raise Exception(
            f"Failed to parse {context} JSON after trying multiple strategies.\n"
            f"Error at line {error_line}, column {error_col}: {str(final_error)}\n"
            f"Context:\n{context_str}\n\n"
            f"The LLM response may be incomplete or contain unescaped characters.\n"
            f"Try increasing maxTokens or simplifying the requirements."
        )


def generate_terraform_code(structured_requirements: str) -> dict:
    """Generate Terraform code from structured requirements using Bedrock.

    Returns:
        dict: {'files': {'main.tf': '...', 'variables.tf': '...', 'outputs.tf': '...'}}
    """
    logger.info("Generating Terraform code (%d chars input)", len(structured_requirements))

    try:
        instructions = instruction_set(
            json.dumps(structured_requirements, indent=2) if isinstance(structured_requirements, dict)
            else structured_requirements
        )
        tf_code_str = _invoke_bedrock_stream(instructions, structured_requirements)

        try:
            terraform_output = _parse_json_with_fallback(tf_code_str, "terraform_code")
        except Exception as parse_error:
            import tempfile, datetime
            timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            debug_file = os.path.join(tempfile.gettempdir(), f"ezbuilt_failed_response_{timestamp}.txt")
            try:
                with open(debug_file, 'w', encoding='utf-8') as f:
                    f.write(tf_code_str)
                    f.write(f"\n\n--- ERROR ---\n{parse_error}")
                logger.warning("Saved unparseable Bedrock response to %s", debug_file)
            except Exception:
                pass
            raise

        if 'files' not in terraform_output:
            raise Exception("Response missing 'files' key")

        files = terraform_output['files']

        if 'main.tf' not in files:
            raise Exception("Response missing 'main.tf' file")

        if not files['main.tf'] or len(files['main.tf'].strip()) < 10:
            raise Exception("Generated main.tf is empty or too short")

        if 'variables.tf' not in files:
            logger.warning("LLM omitted variables.tf — using empty placeholder")
            files['variables.tf'] = "# Variables will be defined here\n"

        if 'outputs.tf' not in files:
            logger.warning("LLM omitted outputs.tf — using empty placeholder")
            files['outputs.tf'] = "# Outputs will be defined here\n"

        for filename, content in files.items():
            if filename.endswith('.tf') and len(content) > 50:
                has_syntax = any(kw in content for kw in [
                    'resource', 'data', 'variable', 'output', 'provider', 'terraform', 'module'
                ])
                if not has_syntax:
                    logger.warning("%s may not contain valid Terraform syntax", filename)

        logger.info("Terraform generation complete: %d files %s",
                    len(files), {k: len(v) for k, v in files.items()})
        return terraform_output

    except ClientError as e:
        logger.error("Bedrock ClientError generating Terraform: %s", e)
        raise Exception(f"Error calling Bedrock API: {str(e)}")
    except Exception as e:
        logger.error("Error generating Terraform code: %s", e)
        raise Exception(f"Error generating Terraform code: {str(e)}")


if __name__ == "__main__":
    user_requirements = input("What do you want to build today? \n")
    structured = structure_requirements(user_requirements)
    print("Structured Requirements:")
    print(structured)

    print("\nGenerating Terraform code...\n")
    code = generate_terraform_code(structured)
    print("Generated Terraform Code:")
    print(code)
