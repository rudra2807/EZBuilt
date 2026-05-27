"""add operation column to deployments

Revision ID: add_operation_to_deployments
Revises: add_rollback_statuses
Create Date: 2026-05-06 00:00:00

"""
from alembic import op
import sqlalchemy as sa

revision = 'add_operation_to_deployments'
down_revision = 'add_rollback_statuses'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        'deployments',
        sa.Column('operation', sa.String(20), nullable=False, server_default='apply')
    )


def downgrade() -> None:
    op.drop_column('deployments', 'operation')
