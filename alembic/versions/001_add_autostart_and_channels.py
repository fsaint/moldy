"""Add auto_start column to agents and channels table

Revision ID: 001
Revises:
Create Date: 2026-02-02

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '001'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add auto_start column to agents table
    op.add_column('agents', sa.Column('auto_start', sa.Boolean(), nullable=True))

    # Set default value for existing rows
    op.execute("UPDATE agents SET auto_start = 0 WHERE auto_start IS NULL")

    # Make column non-nullable (SQLite doesn't support ALTER COLUMN, so we leave it nullable)
    # For other databases, you would do:
    # op.alter_column('agents', 'auto_start', nullable=False)

    # Create channels table
    op.create_table(
        'channels',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('name', sa.String(255), nullable=False, unique=True, index=True),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('is_default', sa.Boolean(), nullable=False, default=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    # Drop channels table
    op.drop_table('channels')

    # Remove auto_start column from agents
    op.drop_column('agents', 'auto_start')
