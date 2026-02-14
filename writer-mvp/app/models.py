from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, Column, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


JSON_TYPE = JSON().with_variant(JSONB(), "postgresql")


class Document(SQLModel, table=True):
    __tablename__ = "documents"

    id: int | None = Field(default=None, primary_key=True)
    owner_id: int | None = Field(default=None)
    lang: str = Field(default="en", max_length=2, index=True)
    text: str = Field(sa_column=Column(Text, nullable=False))
    created_at: datetime = Field(default_factory=utcnow, nullable=False)


class DocVersion(SQLModel, table=True):
    __tablename__ = "doc_versions"
    __table_args__ = (
        Index("ix_doc_versions_document_id_created_at", "document_id", "created_at"),
    )

    id: int | None = Field(default=None, primary_key=True)
    document_id: int = Field(foreign_key="documents.id", nullable=False)
    text: str = Field(sa_column=Column(Text, nullable=False))
    created_at: datetime = Field(default_factory=utcnow, nullable=False)
    parent_version_id: int | None = Field(default=None, foreign_key="doc_versions.id")


class Analysis(SQLModel, table=True):
    __tablename__ = "analyses"
    __table_args__ = (
        Index("ix_analyses_document_version_id_created_at", "document_version_id", "created_at"),
    )

    id: int | None = Field(default=None, primary_key=True)
    document_version_id: int = Field(foreign_key="doc_versions.id", nullable=False)
    engine_version: str = Field(sa_column=Column(String(length=255), nullable=False))
    created_at: datetime = Field(default_factory=utcnow, nullable=False)
    payload_json: dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(JSON_TYPE, nullable=False),
    )


class Finding(SQLModel, table=True):
    __tablename__ = "findings"
    __table_args__ = (
        Index("ix_findings_analysis_id_pass_type", "analysis_id", "pass", "type"),
        UniqueConstraint(
            "analysis_id",
            "type",
            "start",
            "end",
            name="uq_findings_analysis_type_span",
        ),
    )

    id: int | None = Field(default=None, primary_key=True)
    analysis_id: int = Field(foreign_key="analyses.id", nullable=False)
    pass_: str = Field(sa_column=Column("pass", String(length=32), nullable=False))
    type: str = Field(sa_column=Column(String(length=64), nullable=False))
    severity: str = Field(sa_column=Column(String(length=16), nullable=False))
    start: int = Field(nullable=False)
    end: int = Field(nullable=False)
    payload_json: dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(JSON_TYPE, nullable=False),
    )


class Action(SQLModel, table=True):
    __tablename__ = "actions"
    __table_args__ = (
        Index("ix_actions_document_version_id_created_at", "document_version_id", "created_at"),
    )

    id: int | None = Field(default=None, primary_key=True)
    document_version_id: int = Field(foreign_key="doc_versions.id", nullable=False)
    type: str = Field(sa_column=Column(String(length=64), nullable=False))
    constraints_json: dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(JSON_TYPE, nullable=False),
    )
    patch_json: list[dict[str, Any]] = Field(
        default_factory=list,
        sa_column=Column(JSON_TYPE, nullable=False),
    )
    diff_text: str = Field(sa_column=Column(Text, nullable=False))
    created_at: datetime = Field(default_factory=utcnow, nullable=False)
    new_version_id: int | None = Field(default=None, foreign_key="doc_versions.id")


class LoreEntity(SQLModel, table=True):
    __tablename__ = "lore_entities"
    __table_args__ = (
        Index("ix_lore_entities_document_id_kind", "document_id", "kind"),
        UniqueConstraint(
            "document_id",
            "kind",
            "canonical",
            name="uq_lore_entities_document_kind_canonical",
        ),
    )

    id: int | None = Field(default=None, primary_key=True)
    document_id: int = Field(foreign_key="documents.id", nullable=False)
    kind: str = Field(sa_column=Column(String(length=64), nullable=False))
    canonical: str = Field(sa_column=Column(String(length=255), nullable=False))
    variants_json: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSON_TYPE, nullable=False),
    )
    first_seen_at: datetime = Field(default_factory=utcnow, nullable=False)
    last_seen_at: datetime = Field(default_factory=utcnow, nullable=False)
    payload_json: dict[str, Any] | None = Field(
        default=None,
        sa_column=Column(JSON_TYPE, nullable=True),
    )


class TimelineMark(SQLModel, table=True):
    __tablename__ = "timeline_marks"
    __table_args__ = (Index("ix_timeline_marks_document_id", "document_id"),)

    id: int | None = Field(default=None, primary_key=True)
    document_id: int = Field(foreign_key="documents.id", nullable=False)
    label: str = Field(sa_column=Column(String(length=255), nullable=False))
    start: int = Field(nullable=False)
    end: int = Field(nullable=False)
    normalized_hint_json: dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(JSON_TYPE, nullable=False),
    )
    payload_json: dict[str, Any] | None = Field(
        default=None,
        sa_column=Column(JSON_TYPE, nullable=True),
    )


class VoiceProfile(SQLModel, table=True):
    __tablename__ = "voice_profiles"

    id: int | None = Field(default=None, primary_key=True)
    document_id: int = Field(foreign_key="documents.id", nullable=False)
    created_at: datetime = Field(default_factory=utcnow, nullable=False)
    payload_json: dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(JSON_TYPE, nullable=False),
    )
