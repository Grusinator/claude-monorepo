"""Users, recovery codes, sessions, login failures and audit log.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import INET, JSONB

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "bruger",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("navn", sa.String(200), nullable=False),
        sa.Column("email", sa.String(320), nullable=False, unique=True),
        sa.Column("kodeord_hash", sa.String(200), nullable=False),
        sa.Column("totp_secret_krypteret", sa.String(500), nullable=False),
        sa.Column("totp_sidste_trin", sa.BigInteger, nullable=False),
        sa.Column("aktiv", sa.Boolean, nullable=False),
        sa.Column("oprettet", TS, nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "gendannelseskode",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "bruger_id", sa.Integer, sa.ForeignKey("bruger.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("kode_hmac", sa.String(64), nullable=False),
        sa.Column("brugt", TS),
    )
    op.create_index("ix_gendannelseskode_bruger_id", "gendannelseskode", ["bruger_id"])
    op.create_table(
        "bruger_session",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column(
            "bruger_id", sa.Integer, sa.ForeignKey("bruger.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("mfa_ok", sa.Boolean, nullable=False),
        sa.Column("csrf_token", sa.String(64), nullable=False),
        sa.Column("oprettet", TS, nullable=False),
        sa.Column("sidst_brugt", TS, nullable=False),
        sa.Column("udloeber", TS, nullable=False),
        sa.Column("ip", INET),
        sa.Column("user_agent", sa.String(500)),
    )
    op.create_index("ix_bruger_session_bruger_id", "bruger_session", ["bruger_id"])
    op.create_table(
        "login_fejl",
        sa.Column("noegle", sa.String(400), primary_key=True),
        sa.Column("antal", sa.Integer, nullable=False),
        sa.Column("foerste", TS, nullable=False),
        sa.Column("sidste", TS, nullable=False),
        sa.Column("niveau", sa.Integer, nullable=False),
        sa.Column("laast_til", TS),
    )
    op.create_table(
        "audit_log",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("tidspunkt", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("bruger_id", sa.Integer, sa.ForeignKey("bruger.id", ondelete="SET NULL")),
        sa.Column("handling", sa.String(50), nullable=False),
        sa.Column("tabel", sa.String(50)),
        sa.Column("raekke_id", sa.BigInteger),
        sa.Column("foer", JSONB),
        sa.Column("efter", JSONB),
        sa.Column("ip", INET),
        sa.Column("user_agent", sa.String(500)),
    )
    op.create_index("ix_audit_log_handling", "audit_log", ["handling"])


def downgrade() -> None:
    for table in ("audit_log", "login_fejl", "bruger_session", "gendannelseskode", "bruger"):
        op.drop_table(table)
