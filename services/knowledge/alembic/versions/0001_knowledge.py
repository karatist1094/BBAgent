"""Initial PostgreSQL knowledge schema."""

from alembic import op

from knowledge.models import Base

revision = "0001_knowledge"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS knowledge")
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind, checkfirst=True)


def downgrade() -> None:
    op.execute("DROP SCHEMA IF EXISTS knowledge CASCADE")
