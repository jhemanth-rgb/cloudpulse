"""Stage 10 monthly partition extension through 2029 and maintenance helper.

Revision ID: 20261210_0007
Revises: 20261210_0006
Create Date: 2026-12-15
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261210_0007"
down_revision: str | None = "20261210_0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Reusable idempotent monthly partition provisioner for ongoing operations
    op.execute(
        """
        CREATE OR REPLACE FUNCTION ensure_cost_monthly_partitions(
            p_start_month DATE DEFAULT date_trunc('month', now())::date,
            p_months_ahead INT DEFAULT 24
        )
        RETURNS INT
        LANGUAGE plpgsql
        SET search_path = public, pg_temp
        AS $$
        DECLARE
            v_curr DATE := date_trunc('month', p_start_month)::date;
            v_next DATE;
            v_suffix TEXT;
            v_created INT := 0;
            v_idx INT;
        BEGIN
            FOR v_idx IN 0..(GREATEST(p_months_ahead, 1) - 1) LOOP
                v_next := (v_curr + INTERVAL '1 month')::date;
                v_suffix := to_char(v_curr, 'YYYY_MM');

                IF to_regclass('public.canonical_cost_records_' || v_suffix) IS NULL THEN
                    EXECUTE format(
                        'CREATE TABLE IF NOT EXISTS canonical_cost_records_%s PARTITION OF canonical_cost_records FOR VALUES FROM (%L) TO (%L)',
                        v_suffix, v_curr::timestamptz, v_next::timestamptz
                    );
                    v_created := v_created + 1;
                END IF;

                IF to_regclass('public.cost_daily_rollups_' || v_suffix) IS NULL THEN
                    EXECUTE format(
                        'CREATE TABLE IF NOT EXISTS cost_daily_rollups_%s PARTITION OF cost_daily_rollups FOR VALUES FROM (%L) TO (%L)',
                        v_suffix, v_curr, v_next
                    );
                    v_created := v_created + 1;
                END IF;

                v_curr := v_next;
            END LOOP;
            RETURN v_created;
        END;
        $$;
        """
    )

    # Pre-provision 2028-01 through 2029-12 partitions (24 months) immediately
    op.execute("SELECT ensure_cost_monthly_partitions(DATE '2028-01-01', 24);")


def downgrade() -> None:
    op.execute(
        """
        DO $$
        DECLARE
            v_year INT;
            v_month INT;
            v_suffix TEXT;
        BEGIN
            FOR v_year IN 2028..2029 LOOP
                FOR v_month IN 1..12 LOOP
                    v_suffix := format('%s_%s', v_year, lpad(v_month::text, 2, '0'));
                    EXECUTE format('DROP TABLE IF EXISTS canonical_cost_records_%s', v_suffix);
                    EXECUTE format('DROP TABLE IF EXISTS cost_daily_rollups_%s', v_suffix);
                END LOOP;
            END LOOP;
        END
        $$;
        """
    )
    op.execute("DROP FUNCTION IF EXISTS ensure_cost_monthly_partitions(DATE, INT);")
