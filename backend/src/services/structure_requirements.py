import os
import json
import re
import boto3
from botocore.exceptions import ClientError
from model_instructions.generate_terraform_instruction import instruction_set
from dotenv import load_dotenv

# Load environment variables at module level
load_dotenv(".env.local")

# Bedrock config: region and model from env, with defaults
BEDROCK_REGION = os.environ.get("BEDROCK_REGION") or os.environ.get("AWS_REGION") or "us-east-1"
BEDROCK_MODEL_ID = os.environ.get("BEDROCK_MODEL_ID") or "anthropic.claude-3-5-sonnet-v2:0"
print(BEDROCK_MODEL_ID)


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
                
                # Check for stop reason (indicates completion or truncation)
                if "contentBlockStop" in chunk:
                    stop_reason = chunk.get("contentBlockStop", {})
                    print(f"[_invoke_bedrock_stream] Content block stopped: {stop_reason}")
                
                if "messageStop" in chunk:
                    stop_info = chunk.get("messageStop", {})
                    stop_reason = stop_info.get("stopReason", "unknown")
                    print(f"[_invoke_bedrock_stream] Message stopped. Reason: {stop_reason}")
                    if stop_reason == "max_tokens":
                        print("[_invoke_bedrock_stream] WARNING: Response truncated due to max_tokens limit!")
            
            result = "".join(out)
            
            print(f"[_invoke_bedrock_stream] Received {chunk_count} chunks, total length: {len(result)} chars")
            
            # Check if response seems complete
            # For JSON responses, we expect them to end with }
            if result.strip().endswith('}'):
                print("[_invoke_bedrock_stream] Response appears complete (ends with })")
            else:
                print(f"[_invoke_bedrock_stream] WARNING: Response may be incomplete (ends with: '{result[-50:]}')")
            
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
                wait_time = (2 ** attempt) + (0.1 * attempt)  # Exponential backoff
                print(f"[_invoke_bedrock_stream] Retryable error {error_code}, attempt {attempt + 1}/{max_retries}")
                print(f"[_invoke_bedrock_stream] Waiting {wait_time:.1f}s before retry...")
                time.sleep(wait_time)
                continue
            else:
                # Non-retryable error or max retries reached
                raise Exception(f"Bedrock API error ({error_code}): {error_message}")
        
        except Exception as e:
            if attempt < max_retries - 1:
                wait_time = (2 ** attempt) + (0.1 * attempt)
                print(f"[_invoke_bedrock_stream] Error on attempt {attempt + 1}/{max_retries}: {str(e)}")
                print(f"[_invoke_bedrock_stream] Waiting {wait_time:.1f}s before retry...")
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
    print(f"[structure_requirements] Starting to structure requirements (length: {len(requirements)} chars)")

    try:
        model_instructions = structure_requirements_instructions()
        print(f"[structure_requirements] Loaded instructions (length: {len(model_instructions)} chars)")

        print("[structure_requirements] Calling Bedrock API...")
        reqs = _invoke_bedrock_stream(model_instructions, requirements)
        
        # Try to parse as JSON to validate structure
        try:
            structured_json = _parse_json_with_fallback(reqs, "structured_requirements")
            
            # Validate required keys
            if 'project_metadata' not in structured_json:
                raise Exception("Response missing 'project_metadata' key")
            if 'components' not in structured_json:
                raise Exception("Response missing 'components' key")
            
            # Return as JSON string for consistency
            print(f"[structure_requirements] Completed! Response length: {len(reqs)}")
            return json.dumps(structured_json)
            
        except Exception as parse_error:
            print(f"[structure_requirements] Failed to parse response as JSON: {str(parse_error)}")
            # If it's not valid JSON, try to return it as-is and let downstream handle it
            # But log a warning
            print(f"[structure_requirements] WARNING: Returning unparsed response")
            return reqs

    except ClientError as e:
        print(f"[structure_requirements] ERROR: {str(e)}")
        raise Exception(f"Error structuring requirements: {str(e)}")
    except Exception as e:
        print(f"[structure_requirements] ERROR: {str(e)}")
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
        print(f"[_parse_json_with_fallback] Strategy 1 (direct parse) failed: {str(e1)}")
    
    # Strategy 2: Use ast.literal_eval as a more lenient parser
    # This handles some Python-style formatting that might slip through
    try:
        import ast
        result = ast.literal_eval(json_str)
        if isinstance(result, dict):
            return result
    except Exception as e2:
        print(f"[_parse_json_with_fallback] Strategy 2 (ast.literal_eval) failed: {str(e2)}")
    
    # Strategy 3: Extract JSON object and try parsing
    try:
        start = json_str.find('{')
        end = json_str.rfind('}')
        if start != -1 and end != -1 and end > start:
            extracted = json_str[start:end+1]
            return json.loads(extracted)
    except json.JSONDecodeError as e3:
        print(f"[_parse_json_with_fallback] Strategy 3 (extract and parse) failed: {str(e3)}")
    
    # Strategy 4: Try demjson3 if available (most lenient JSON parser)
    try:
        import demjson3
        return demjson3.decode(json_str)
    except ImportError:
        print("[_parse_json_with_fallback] demjson3 not available, skipping strategy 4")
    except Exception as e4:
        print(f"[_parse_json_with_fallback] Strategy 4 (demjson3) failed: {str(e4)}")
    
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
    """Generate Terraform code from structured requirements using Bedrock
    
    Returns:
        dict: Dictionary with 'files' key containing terraform files
              e.g., {'files': {'main.tf': '...', 'variables.tf': '...', 'outputs.tf': '...'}}
    """
    print(f"[generate_terraform_code] Starting generation (input length: {len(structured_requirements)} chars)")

    try:
        instructions = instruction_set(
            json.dumps(structured_requirements, indent=2) if isinstance(structured_requirements, dict) 
            else structured_requirements
        )
        print(f"[generate_terraform_code] Generated instructions (length: {len(instructions)} chars)")

        print("[generate_terraform_code] Calling Bedrock API...")
        tf_code_str = _invoke_bedrock_stream(instructions, structured_requirements)

        print(f"[generate_terraform_code] Received response (length: {len(tf_code_str)} chars)")
        
        # Use the robust JSON parser
        try:
            terraform_output = _parse_json_with_fallback(tf_code_str, "terraform_code")
            print("[generate_terraform_code] Successfully parsed JSON response")
        except Exception as parse_error:
            print(f"[generate_terraform_code] JSON parsing failed: {str(parse_error)}")
            
            # Save the problematic response for debugging
            import tempfile
            import datetime
            timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            debug_file = os.path.join(tempfile.gettempdir(), f"ezbuilt_failed_response_{timestamp}.txt")
            try:
                with open(debug_file, 'w', encoding='utf-8') as f:
                    f.write("=== BEDROCK RESPONSE ===\n")
                    f.write(tf_code_str)
                    f.write("\n\n=== ERROR ===\n")
                    f.write(str(parse_error))
                print(f"[generate_terraform_code] Saved problematic response to: {debug_file}")
            except Exception as save_error:
                print(f"[generate_terraform_code] Failed to save debug file: {str(save_error)}")
            
            raise

        # Validate response structure
        if 'files' not in terraform_output:
            raise Exception(
                "Response missing 'files' key. "
                "The LLM did not return the expected JSON structure. "
                "Expected: {\"files\": {\"main.tf\": \"...\", ...}}"
            )
        
        files = terraform_output['files']
        
        if 'main.tf' not in files:
            raise Exception(
                "Response missing 'main.tf' file. "
                "The LLM must generate at least a main.tf file."
            )
        
        # Validate that main.tf is not empty
        if not files['main.tf'] or len(files['main.tf'].strip()) < 10:
            raise Exception(
                "Generated main.tf is empty or too short. "
                "The LLM did not generate valid Terraform code."
            )
        
        # Create empty files for missing optional files
        if 'variables.tf' not in files:
            print("[generate_terraform_code] WARNING: Response missing 'variables.tf', creating empty file")
            files['variables.tf'] = "# Variables will be defined here\n"
        
        if 'outputs.tf' not in files:
            print("[generate_terraform_code] WARNING: Response missing 'outputs.tf', creating empty file")
            files['outputs.tf'] = "# Outputs will be defined here\n"
        
        # Validate that files contain valid-looking Terraform code
        for filename, content in files.items():
            if filename.endswith('.tf'):
                # Basic sanity check - Terraform files should contain certain keywords
                if len(content) > 50:  # Only check non-trivial files
                    has_terraform_syntax = any(keyword in content for keyword in [
                        'resource', 'data', 'variable', 'output', 'provider', 'terraform', 'module'
                    ])
                    if not has_terraform_syntax:
                        print(f"[generate_terraform_code] WARNING: {filename} may not contain valid Terraform syntax")
        
        print(f"[generate_terraform_code] Completed! Generated {len(files)} files")
        
        # Log file sizes for debugging
        for filename, content in files.items():
            print(f"[generate_terraform_code]   - {filename}: {len(content)} chars")
        
        return terraform_output

    except ClientError as e:
        print(f"[generate_terraform_code] Bedrock API ERROR: {str(e)}")
        raise Exception(f"Error calling Bedrock API: {str(e)}")
    except Exception as e:
        print(f"[generate_terraform_code] ERROR: {str(e)}")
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
