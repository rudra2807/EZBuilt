#!/usr/bin/env python3
"""
AWS Connectivity Test Script

Run this to verify that the backend server can connect to AWS services.
This helps diagnose deployment issues related to AWS credentials and network connectivity.

Usage:
    python test_aws_connectivity.py
"""

import os
import sys
import boto3
from botocore.exceptions import ClientError, NoCredentialsError, PartialCredentialsError

def print_header(text):
    """Print formatted header"""
    print("\n" + "=" * 70)
    print(f"  {text}")
    print("=" * 70)

def print_success(text):
    """Print success message"""
    print(f"✅ {text}")

def print_error(text):
    """Print error message"""
    print(f"❌ {text}")

def print_info(text):
    """Print info message"""
    print(f"ℹ️  {text}")

def test_environment_variables():
    """Test if required environment variables are set"""
    print_header("1. Environment Variables")
    
    required_vars = {
        'AWS_REGION': os.environ.get('AWS_REGION'),
        'EZBUILT_TERRAFORM_SOURCE_BUCKET': os.environ.get('EZBUILT_TERRAFORM_SOURCE_BUCKET'),
    }
    
    optional_vars = {
        'AWS_ACCESS_KEY_ID': os.environ.get('AWS_ACCESS_KEY_ID'),
        'AWS_SECRET_ACCESS_KEY': os.environ.get('AWS_SECRET_ACCESS_KEY'),
    }
    
    all_set = True
    
    for var, value in required_vars.items():
        if value:
            print_success(f"{var} = {value}")
        else:
            print_error(f"{var} is NOT SET (required)")
            all_set = False
    
    for var, value in optional_vars.items():
        if value:
            # Don't print actual secret values
            masked = value[:4] + "..." + value[-4:] if len(value) > 8 else "***"
            print_success(f"{var} = {masked}")
        else:
            print_info(f"{var} is NOT SET (will use default credentials)")
    
    return all_set

def test_aws_credentials():
    """Test if AWS credentials are valid"""
    print_header("2. AWS Credentials")
    
    try:
        region = os.environ.get('AWS_REGION', 'us-east-1')
        sts = boto3.client('sts', region_name=region)
        identity = sts.get_caller_identity()
        
        print_success("AWS credentials are valid!")
        print_info(f"Account ID: {identity['Account']}")
        print_info(f"User ARN: {identity['Arn']}")
        print_info(f"User ID: {identity['UserId']}")
        return True
        
    except NoCredentialsError:
        print_error("No AWS credentials found!")
        print_info("Set AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY in .env.local")
        print_info("Or configure AWS CLI: aws configure")
        return False
        
    except PartialCredentialsError:
        print_error("Incomplete AWS credentials!")
        print_info("Both AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY are required")
        return False
        
    except ClientError as e:
        print_error(f"AWS credentials are invalid: {e}")
        return False
        
    except Exception as e:
        print_error(f"Failed to verify credentials: {e}")
        return False

def test_sts_connectivity():
    """Test connectivity to AWS STS"""
    print_header("3. AWS STS Connectivity")
    
    try:
        region = os.environ.get('AWS_REGION', 'us-east-1')
        sts = boto3.client('sts', region_name=region)
        
        # Try to get caller identity (requires network access to STS)
        sts.get_caller_identity()
        
        print_success(f"Can connect to STS endpoint in {region}")
        print_info(f"Endpoint: https://sts.{region}.amazonaws.com")
        return True
        
    except Exception as e:
        print_error(f"Cannot connect to STS: {e}")
        print_info("Check network connectivity and firewall rules")
        return False

def test_s3_access():
    """Test access to S3 bucket"""
    print_header("4. S3 Bucket Access")
    
    bucket = os.environ.get('EZBUILT_TERRAFORM_SOURCE_BUCKET')
    
    if not bucket:
        print_error("EZBUILT_TERRAFORM_SOURCE_BUCKET not set")
        return False
    
    try:
        s3 = boto3.client('s3')
        
        # Try to list bucket (requires s3:ListBucket permission)
        s3.head_bucket(Bucket=bucket)
        
        print_success(f"Can access S3 bucket: {bucket}")
        
        # Try to list objects
        response = s3.list_objects_v2(Bucket=bucket, MaxKeys=1)
        object_count = response.get('KeyCount', 0)
        print_info(f"Bucket contains objects: {object_count > 0}")
        
        return True
        
    except ClientError as e:
        error_code = e.response['Error']['Code']
        if error_code == '404':
            print_error(f"S3 bucket does not exist: {bucket}")
        elif error_code == '403':
            print_error(f"Access denied to S3 bucket: {bucket}")
            print_info("Check IAM permissions for s3:ListBucket and s3:GetObject")
        else:
            print_error(f"S3 error: {error_code} - {e}")
        return False
        
    except Exception as e:
        print_error(f"Failed to access S3: {e}")
        return False

def test_role_assumption():
    """Test role assumption (if role ARN is provided)"""
    print_header("5. IAM Role Assumption (Optional)")
    
    # This is optional - only test if user provides a role ARN
    print_info("To test role assumption, provide:")
    print_info("  - ROLE_ARN environment variable")
    print_info("  - EXTERNAL_ID environment variable")
    
    role_arn = os.environ.get('TEST_ROLE_ARN')
    external_id = os.environ.get('TEST_EXTERNAL_ID')
    
    if not role_arn or not external_id:
        print_info("Skipping role assumption test (not configured)")
        return True
    
    try:
        region = os.environ.get('AWS_REGION', 'us-east-1')
        sts = boto3.client('sts', region_name=region)
        
        response = sts.assume_role(
            RoleArn=role_arn,
            RoleSessionName='EZBuilt-Test-Session',
            ExternalId=external_id,
            DurationSeconds=900  # 15 minutes
        )
        
        print_success(f"Successfully assumed role: {role_arn}")
        print_info(f"Session expires at: {response['Credentials']['Expiration']}")
        return True
        
    except ClientError as e:
        error_code = e.response['Error']['Code']
        if error_code == 'AccessDenied':
            print_error("Access denied when assuming role")
            print_info("Check role trust policy and external ID")
        else:
            print_error(f"Role assumption failed: {error_code} - {e}")
        return False
        
    except Exception as e:
        print_error(f"Failed to assume role: {e}")
        return False

def main():
    """Run all tests"""
    print("\n" + "🔍 EZBuilt AWS Connectivity Test" + "\n")
    print("This script verifies that the backend can connect to AWS services.")
    print("Run this before attempting deployments to diagnose issues early.")
    
    # Load environment variables from .env.local if it exists
    try:
        from dotenv import load_dotenv
        if os.path.exists('.env.local'):
            load_dotenv('.env.local')
            print_info("Loaded environment variables from .env.local")
    except ImportError:
        print_info("python-dotenv not installed, using system environment variables")
    
    # Run all tests
    results = {
        'Environment Variables': test_environment_variables(),
        'AWS Credentials': test_aws_credentials(),
        'STS Connectivity': test_sts_connectivity(),
        'S3 Access': test_s3_access(),
        'Role Assumption': test_role_assumption(),
    }
    
    # Print summary
    print_header("Summary")
    
    passed = sum(1 for v in results.values() if v)
    total = len(results)
    
    for test_name, result in results.items():
        if result:
            print_success(f"{test_name}: PASSED")
        else:
            print_error(f"{test_name}: FAILED")
    
    print(f"\n{passed}/{total} tests passed")
    
    if passed == total:
        print("\n🎉 All tests passed! Your backend is ready to deploy infrastructure.")
        return 0
    else:
        print("\n⚠️  Some tests failed. Fix the issues above before deploying.")
        print("See backend/DEPLOYMENT_TROUBLESHOOTING.md for detailed solutions.")
        return 1

if __name__ == '__main__':
    sys.exit(main())
