from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlmodel import Session, select

from app.models import (
    Action,
    Analysis,
    Document,
    DocVersion,
    Finding,
    LoreEntity,
    TimelineMark,
    VoiceProfile,
)


def create_document_with_initial_version(
    session: Session,
    *,
    text: str,
    lang: str,
    owner_id: int | None = None,
) -> tuple[Document, DocVersion]:
    document = Document(text=text, lang=lang, owner_id=owner_id)
    session.add(document)
    session.flush()

    version = DocVersion(document_id=document.id, text=text, parent_version_id=None)
    session.add(version)
    session.flush()

    return document, version


def get_document(session: Session, document_id: int) -> Document | None:
    return session.get(Document, document_id)


def get_version(session: Session, version_id: int) -> DocVersion | None:
    return session.get(DocVersion, version_id)


def get_latest_version(session: Session, document_id: int) -> DocVersion | None:
    statement = (
        select(DocVersion)
        .where(DocVersion.document_id == document_id)
        .order_by(DocVersion.created_at.desc(), DocVersion.id.desc())
        .limit(1)
    )
    return session.exec(statement).first()


def list_document_versions(
    session: Session,
    document_id: int,
    *,
    limit: int | None = None,
) -> list[DocVersion]:
    statement = (
        select(DocVersion)
        .where(DocVersion.document_id == document_id)
        .order_by(DocVersion.created_at.asc(), DocVersion.id.asc())
    )
    if limit is not None:
        statement = statement.limit(limit)
    return list(session.exec(statement).all())


def create_document_version(
    session: Session,
    *,
    document_id: int,
    text: str,
    parent_version_id: int | None,
) -> DocVersion:
    version = DocVersion(document_id=document_id, text=text, parent_version_id=parent_version_id)
    session.add(version)
    session.flush()
    return version


def create_analysis(
    session: Session,
    *,
    document_version_id: int,
    engine_version: str,
    payload_json: dict[str, Any],
) -> Analysis:
    analysis = Analysis(
        document_version_id=document_version_id,
        engine_version=engine_version,
        payload_json=payload_json,
    )
    session.add(analysis)
    session.flush()
    return analysis


def get_analysis(session: Session, analysis_id: int) -> Analysis | None:
    return session.get(Analysis, analysis_id)


def get_latest_analysis_for_version(session: Session, version_id: int) -> Analysis | None:
    statement = (
        select(Analysis)
        .where(Analysis.document_version_id == version_id)
        .order_by(Analysis.created_at.desc(), Analysis.id.desc())
        .limit(1)
    )
    return session.exec(statement).first()


def list_analyses_for_document(session: Session, document_id: int) -> list[Analysis]:
    statement = (
        select(Analysis)
        .join(DocVersion, Analysis.document_version_id == DocVersion.id)
        .where(DocVersion.document_id == document_id)
        .order_by(Analysis.created_at.asc(), Analysis.id.asc())
    )
    return list(session.exec(statement).all())


def upsert_finding(
    session: Session,
    *,
    analysis_id: int,
    pass_value: str,
    finding_type: str,
    severity: str,
    start: int,
    end: int,
    payload_json: dict[str, Any],
) -> Finding:
    statement = (
        select(Finding)
        .where(Finding.analysis_id == analysis_id)
        .where(Finding.type == finding_type)
        .where(Finding.start == start)
        .where(Finding.end == end)
        .limit(1)
    )
    existing = session.exec(statement).first()
    if existing:
        existing.pass_ = pass_value
        existing.severity = severity
        existing.payload_json = payload_json
        session.add(existing)
        session.flush()
        return existing

    finding = Finding(
        analysis_id=analysis_id,
        pass_=pass_value,
        type=finding_type,
        severity=severity,
        start=start,
        end=end,
        payload_json=payload_json,
    )
    session.add(finding)
    session.flush()
    return finding


def list_findings_for_pass(session: Session, analysis_id: int, pass_value: str) -> list[Finding]:
    statement = (
        select(Finding)
        .where(Finding.analysis_id == analysis_id)
        .where(Finding.pass_ == pass_value)
        .order_by(Finding.start.asc(), Finding.end.asc(), Finding.id.asc())
    )
    return list(session.exec(statement).all())


def create_action(
    session: Session,
    *,
    document_version_id: int,
    action_type: str,
    constraints_json: dict[str, Any],
    patch_json: list[dict[str, Any]],
    diff_text: str,
    new_version_id: int,
) -> Action:
    action = Action(
        document_version_id=document_version_id,
        type=action_type,
        constraints_json=constraints_json,
        patch_json=patch_json,
        diff_text=diff_text,
        new_version_id=new_version_id,
    )
    session.add(action)
    session.flush()
    return action


def list_lore_entities(session: Session, document_id: int) -> list[LoreEntity]:
    statement = (
        select(LoreEntity)
        .where(LoreEntity.document_id == document_id)
        .order_by(LoreEntity.kind.asc(), LoreEntity.canonical.asc())
    )
    return list(session.exec(statement).all())


def upsert_lore_entity(
    session: Session,
    *,
    document_id: int,
    kind: str,
    canonical: str,
    variants: list[str],
    first_seen_at: datetime,
    last_seen_at: datetime,
    payload_json: dict[str, Any] | None,
) -> LoreEntity:
    statement = (
        select(LoreEntity)
        .where(LoreEntity.document_id == document_id)
        .where(LoreEntity.kind == kind)
        .where(LoreEntity.canonical == canonical)
        .limit(1)
    )
    existing = session.exec(statement).first()
    if existing:
        existing.variants_json = sorted(set(existing.variants_json).union(variants))
        existing.first_seen_at = min(existing.first_seen_at, first_seen_at)
        existing.last_seen_at = max(existing.last_seen_at, last_seen_at)
        existing.payload_json = payload_json
        session.add(existing)
        session.flush()
        return existing

    entity = LoreEntity(
        document_id=document_id,
        kind=kind,
        canonical=canonical,
        variants_json=sorted(set(variants)),
        first_seen_at=first_seen_at,
        last_seen_at=last_seen_at,
        payload_json=payload_json,
    )
    session.add(entity)
    session.flush()
    return entity


def list_timeline_marks(session: Session, document_id: int) -> list[TimelineMark]:
    statement = (
        select(TimelineMark)
        .where(TimelineMark.document_id == document_id)
        .order_by(TimelineMark.start.asc(), TimelineMark.end.asc(), TimelineMark.id.asc())
    )
    return list(session.exec(statement).all())


def upsert_timeline_mark(
    session: Session,
    *,
    document_id: int,
    label: str,
    start: int,
    end: int,
    normalized_hint_json: dict[str, Any],
    payload_json: dict[str, Any] | None,
) -> TimelineMark:
    statement = (
        select(TimelineMark)
        .where(TimelineMark.document_id == document_id)
        .where(TimelineMark.label == label)
        .where(TimelineMark.start == start)
        .where(TimelineMark.end == end)
    )
    candidates = list(session.exec(statement).all())
    for candidate in candidates:
        if candidate.normalized_hint_json != normalized_hint_json:
            continue
        existing_version = (candidate.payload_json or {}).get("evidence", {}).get("version_id")
        incoming_version = (payload_json or {}).get("evidence", {}).get("version_id")
        if existing_version != incoming_version:
            continue
        candidate.payload_json = payload_json
        session.add(candidate)
        session.flush()
        return candidate

    mark = TimelineMark(
        document_id=document_id,
        label=label,
        start=start,
        end=end,
        normalized_hint_json=normalized_hint_json,
        payload_json=payload_json,
    )
    session.add(mark)
    session.flush()
    return mark


def create_voice_profile(
    session: Session,
    *,
    document_id: int,
    payload_json: dict[str, Any],
) -> VoiceProfile:
    profile = VoiceProfile(document_id=document_id, payload_json=payload_json)
    session.add(profile)
    session.flush()
    return profile


def get_latest_voice_profile(session: Session, document_id: int) -> VoiceProfile | None:
    statement = (
        select(VoiceProfile)
        .where(VoiceProfile.document_id == document_id)
        .order_by(VoiceProfile.created_at.desc(), VoiceProfile.id.desc())
        .limit(1)
    )
    return session.exec(statement).first()
