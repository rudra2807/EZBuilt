import uuid
from datetime import datetime
import boto3
from sqlalchemy.ext.asyncio import AsyncSession
from src.database.repositories import AWSIntegrationRepository

def generate_external_id(user_id: str) -> str:
    """Generate unique external ID for cross-account access"""
    return f"ezbuilt-{user_id}-{uuid.uuid4().hex[:8]}"

# def save_pending_connection(user_id: str, external_id: str):
#     """Save pending connection to database"""
#     connections_db[external_id] = {
#         'user_id': user_id,
#         'external_id': external_id,
#         'status': 'pending',
#         'created_at': datetime.utcnow().isoformat()
#     }

async def get_user_by_external_id(external_id: str, db: AsyncSession):
    """Get user by external ID from PostgreSQL"""
    repo = AWSIntegrationRepository(db)
    integration = await repo.get_by_external_id(external_id)
    
    if not integration:
        return None
    
    return {
        'user_id': integration.user_id,
        'external_id': integration.external_id,
        'roleArn': integration.role_arn
    }

# def save_role_arn(user_id: str, role_arn: str):
#     """Save role ARN to user record"""
#     if user_id not in users_db:
#         users_db[user_id] = {}
    
#     users_db[user_id]['role_arn'] = role_arn
#     users_db[user_id]['connected_at'] = datetime.utcnow().isoformat()
    
#     # Update connection status
#     for external_id, conn in connections_db.items():
#         if conn['user_id'] == user_id:
#             connections_db[external_id]['status'] = 'connected'
#             connections_db[external_id]['role_arn'] = role_arn

async def get_user(user_id: str, db: AsyncSession):
    """Get user's AWS connection from PostgreSQL"""
    repo = AWSIntegrationRepository(db)
    integration = await repo.get_active_integration(user_id)
    
    if not integration:
        return None
    
    return {
        'roleArn': integration.role_arn,
        'externalId': integration.external_id,
        'aws_account_id': integration.aws_account_id
    }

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