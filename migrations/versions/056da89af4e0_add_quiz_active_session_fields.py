
"""add quiz active session fields

Revision ID: 056da89af4e0
Revises: 5e758643404f
"""

from alembic import op
import sqlalchemy as sa


revision = '056da89af4e0'
down_revision = '5e758643404f'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('student_attempts', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                'quiz_session_token_hash',
                sa.String(length=64),
                nullable=True
            )
        )

        batch_op.add_column(
            sa.Column(
                'quiz_session_expires_at',
                sa.DateTime(),
                nullable=True
            )
        )


def downgrade():
    with op.batch_alter_table('student_attempts', schema=None) as batch_op:
        batch_op.drop_column('quiz_session_expires_at')
        batch_op.drop_column('quiz_session_token_hash')
