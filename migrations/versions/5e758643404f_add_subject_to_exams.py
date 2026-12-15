
"""add subject to exams

Revision ID: 5e758643404f
Revises: 8c433a574795
"""

from alembic import op
import sqlalchemy as sa


revision = '5e758643404f'
down_revision = '8c433a574795'
branch_labels = None
depends_on = None


def upgrade():
    # 1. Add subject temporarily as nullable.
    op.add_column(
        'exams',
        sa.Column(
            'subject',
            sa.String(length=100),
            nullable=True,
        )
    )

    # 2. Preserve existing exams by assigning a default subject.
    op.execute(
        "UPDATE exams SET subject = 'Other' WHERE subject IS NULL"
    )

    # 3. Require subject for all exams going forward.
    op.alter_column(
        'exams',
        'subject',
        existing_type=sa.String(length=100),
        nullable=False,
    )


def downgrade():
    op.drop_column('exams', 'subject')
