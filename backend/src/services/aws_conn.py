import uuid
import boto3

def generate_external_id(user_id: str) -> str:
    """Generate unique external ID for cross-account access"""
    return f"ezbuilt-{user_id}-{uuid.uuid4().hex[:8]}"

def assume_role(role_arn: str, external_id: str):
    """
    Assume role in user's AWS account
    
    Args:
        role_arn: IAM role ARN to assume
        external_id: External ID for security
        
    Returns:
        dict: AWS credentials (AccessKeyId, SecretAccessKey, SessionToken)
        
    Raises:
        Exception: If role assumption fails
    """
    import os
    
    # Get AWS region from environment
    region = os.environ.get('AWS_REGION', 'us-east-1')
    
    # Create STS client with explicit region
    # Note: This requires the backend server to have AWS credentials configured
    # via environment variables (AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY)
    # or IAM instance role if running on EC2
    try:
        sts = boto3.client('sts', region_name=region)
    except Exception as e:
        raise Exception(f"Failed to create STS client: {str(e)}. Ensure AWS credentials are configured on the backend server.")
    
    try:
        response = sts.assume_role(
            RoleArn=role_arn,
            RoleSessionName='EZBuilt-Session',
            ExternalId=external_id,
            DurationSeconds=3600
        )
        return response['Credentials']
    except sts.exceptions.ClientError as e:
        error_code = e.response['Error']['Code']
        error_msg = e.response['Error']['Message']
        raise Exception(f"Failed to assume role: {error_code} - {error_msg}")
    except Exception as e:
        raise Exception(f"Failed to assume role: {str(e)}")
