"""add workbench versioned schema

Revision ID: 202602140002
Revises: 202602140001
Create Date: 2026-02-14 10:30:00.000000
"""

from typing import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "202602140002"
down_revision: str | None = "202602140001"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def _json_type() -> sa.JSON:
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    json_type = _json_type()

    op.add_column("documents", sa.Column("owner_id", sa.Integer(), nullable=True))
    op.add_column(
        "documents",
        sa.Column("lang", sa.String(length=2), nullable=False, server_default="en"),
    )
    op.execute(
        sa.text(
            "UPDATE documents SET lang = CASE "
            "WHEN lower(language) LIKE 'de%' THEN 'de' "
            "ELSE 'en' END"
        )
    )
    op.alter_column("documents", "lang", server_default=None)
    op.drop_index(op.f("ix_documents_language"), table_name="documents")
    op.drop_column("documents", "language")
    op.drop_column("documents", "updated_at")

    op.create_table(
        "doc_versions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("parent_version_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"]),
        sa.ForeignKeyConstraint(["parent_version_id"], ["doc_versions.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_doc_versions_document_id_created_at",
        "doc_versions",
        ["document_id", "created_at"],
        unique=False,
    )

    op.create_table(
        "analyses",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("document_version_id", sa.Integer(), nullable=False),
        sa.Column("engine_version", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload_json", json_type, nullable=False),
        sa.ForeignKeyConstraint(["document_version_id"], ["doc_versions.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_analyses_document_version_id_created_at",
        "analyses",
        ["document_version_id", "created_at"],
        unique=False,
    )

    op.create_table(
        "findings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("analysis_id", sa.Integer(), nullable=False),
        sa.Column("pass", sa.String(length=32), nullable=False),
        sa.Column("type", sa.String(length=64), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("start", sa.Integer(), nullable=False),
        sa.Column("end", sa.Integer(), nullable=False),
        sa.Column("payload_json", json_type, nullable=False),
        sa.ForeignKeyConstraint(["analysis_id"], ["analyses.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "analysis_id",
            "type",
            "start",
            "end",
            name="uq_findings_analysis_type_span",
        ),
    )
    op.create_index(
        "ix_findings_analysis_id_pass_type",
        "findings",
        ["analysis_id", "pass", "type"],
        unique=False,
    )

    op.create_table(
        "actions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("document_version_id", sa.Integer(), nullable=False),
        sa.Column("type", sa.String(length=64), nullable=False),
        sa.Column("constraints_json", json_type, nullable=False),
        sa.Column("patch_json", json_type, nullable=False),
        sa.Column("diff_text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("new_version_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["document_version_id"], ["doc_versions.id"]),
        sa.ForeignKeyConstraint(["new_version_id"], ["doc_versions.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_actions_document_version_id_created_at",
        "actions",
        ["document_version_id", "created_at"],
        unique=False,
    )

    op.create_table(
        "lore_entities",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=64), nullable=False),
        sa.Column("canonical", sa.String(length=255), nullable=False),
        sa.Column("variants_json", json_type, nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload_json", json_type, nullable=True),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "document_id",
            "kind",
            "canonical",
            name="uq_lore_entities_document_kind_canonical",
        ),
    )
    op.create_index(
        "ix_lore_entities_document_id_kind",
        "lore_entities",
        ["document_id", "kind"],
        unique=False,
    )

    op.create_table(
        "timeline_marks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(length=255), nullable=False),
        sa.Column("start", sa.Integer(), nullable=False),
        sa.Column("end", sa.Integer(), nullable=False),
        sa.Column("normalized_hint_json", json_type, nullable=False),
        sa.Column("payload_json", json_type, nullable=True),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_timeline_marks_document_id",
        "timeline_marks",
        ["document_id"],
        unique=False,
    )

    op.create_table(
        "voice_profiles",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload_json", json_type, nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"]),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_index(op.f("ix_documents_lang"), "documents", ["lang"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_documents_lang"), table_name="documents")

    op.drop_table("voice_profiles")

    op.drop_index("ix_timeline_marks_document_id", table_name="timeline_marks")
    op.drop_table("timeline_marks")

    op.drop_index("ix_lore_entities_document_id_kind", table_name="lore_entities")
    op.drop_table("lore_entities")

    op.drop_index("ix_actions_document_version_id_created_at", table_name="actions")
    op.drop_table("actions")

    op.drop_index("ix_findings_analysis_id_pass_type", table_name="findings")
    op.drop_table("findings")

    op.drop_index("ix_analyses_document_version_id_created_at", table_name="analyses")
    op.drop_table("analyses")

    op.drop_index("ix_doc_versions_document_id_created_at", table_name="doc_versions")
    op.drop_table("doc_versions")

    op.add_column("documents", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False))
    op.add_column("documents", sa.Column("language", sa.String(length=16), nullable=False))
    op.create_index(op.f("ix_documents_language"), "documents", ["language"], unique=False)
    op.drop_column("documents", "lang")
    op.drop_column("documents", "owner_id")
