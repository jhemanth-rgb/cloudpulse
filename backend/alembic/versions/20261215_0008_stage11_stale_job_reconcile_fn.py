"""Stage 11 SECURITY DEFINER stale-job lookup helper for cron reconciliation.

Revision ID: 20261215_0008
Revises: 20261210_0007
Create Date: 2026-12-15
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261215_0008"
down_revision: str | None = "20261210_0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION ingestion_list_stale_jobs(p_cutoff TIMESTAMPTZ)
        RETURNS TABLE (
            job_id UUID,
            organization_id UUID,
            status VARCHAR(24)
        )
        LANGUAGE SQL
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
            SELECT j.id AS job_id, j.organization_id, j.status
            FROM billing_import_jobs j
            WHERE j.status IN (
                'queued',
                'validating',
                'parsing',
                'normalizing',
                'storing',
                'aggregating'
            )
              AND j.created_at < p_cutoff
            ORDER BY j.created_at ASC
            LIMIT 200;
        $$;
        """
    )
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'cloudpulse_app') THEN
                GRANT EXECUTE ON FUNCTION ingestion_list_stale_jobs(TIMESTAMPTZ) TO cloudpulse_app;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS ingestion_list_stale_jobs(TIMESTAMPTZ);")
