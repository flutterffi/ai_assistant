"""add sources column to messages (RAG citations)

Revision ID: 0003_message_sources
Revises: 0002_documents
Create Date: 2011-03-01
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003_message_sources"
down_revision: Union[str, None] = "0002_documents"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("sources", sa.Text(), server_default="", nullable=True))


def downgrade() -> None:
    op.drop_column("messages", "sources")
