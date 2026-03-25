"""add rollback statuses to deployment

Revision ID: add_rollback_statuses
Revises: 5245a315e841
Create Date: 2026-03-14 17:05:00

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'add_rollback_statuses'
down_revision = '5245a315e841'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """
    Add new rollback-related statuses to DeploymentStatus enum.
    
    New statuses:
    - ROLLING_BACK: Deployment failed, automatic rollback in progress
    - ROLLED_BACK: Rollback completed successfully, no resources remain
    - ROLLBACK_FAILED: Rollback failed, partial resources may still exist
    """
    # PostgreSQL requires ALTER TYPE to add enum values
    op.execute("""
        ALTER TYPE deploymentstatus ADD VALUE IF NOT EXISTS 'ROLLING_BACK';
    """)
    op.execute("""
        ALTER TYPE deploymentstatus ADD VALUE IF NOT EXISTS 'ROLLED_BACK';
    """)
    op.execute("""
        ALTER TYPE deploymentstatus ADD VALUE IF NOT EXISTS 'ROLLBACK_FAILED';
    """)


def downgrade() -> None:
    """
    Note: PostgreSQL does not support removing enum values directly.
    To downgrade, you would need to:
    1. Create a new enum type without the rollback statuses
    2. Alter the column to use the new type
    3. Drop the old type
    
    This is complex and risky, so we don't implement automatic downgrade.
    If you need to downgrade, manually update any deployments with rollback
    statuses to 'FAILED' first, then run the SQL commands above.
    """
    pass
