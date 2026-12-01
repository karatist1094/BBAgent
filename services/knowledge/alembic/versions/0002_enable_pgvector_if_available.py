"""Enable pgvector extension when available on the PostgreSQL server."""

from alembic import op

revision = "0002_pgvector_optional"
down_revision = "0001_knowledge"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE knowledge.rules
        SET embedding = NULL
        WHERE embedding IS NOT NULL AND jsonb_typeof(embedding) = 'null';
        """
    )
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_available_extensions WHERE name = 'vector') THEN
                CREATE EXTENSION IF NOT EXISTS vector;
            END IF;
        EXCEPTION
            WHEN insufficient_privilege OR undefined_file THEN
                NULL;
        END $$;
        """
    )


def downgrade() -> None:
    # Extension may be shared by other schemas or absent on plain PostgreSQL.
    pass
