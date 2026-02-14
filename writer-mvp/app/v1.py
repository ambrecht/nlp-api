from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlmodel import Session

from app import crud, nlp, tooling
from app.db import get_session
from app.models import Analysis, Document, DocVersion
from app.schemas import (
    AdverbToolItem,
    AdverbToolResponse,
    AnalysisReadResponse,
    AnalyzeVersionResponse,
    DescriptionToolItem,
    DescriptionToolResponse,
    DocumentCreateRequest,
    DocumentCreateResponse,
    DocumentMetadataResponse,
    DocumentVersionCreateRequest,
    DocumentVersionCreateResponse,
    FindingResponse,
    FindingsListResponse,
    KwicResponse,
    LoreEntitiesResponse,
    LoreEntityResponse,
    RemoveAdverbsActionRequest,
    RemoveAdverbsActionResponse,
    TensePovDistanceResponse,
    TensePovSentenceMarker,
    TimelineMarkResponse,
    TimelineResponse,
    VersionReadResponse,
    VoiceCheckFindingResponse,
    VoiceCheckResponse,
    VoiceProfileRequest,
    VoiceProfileResponse,
)
from app.text_ops import (
    apply_delete_patch,
    build_unified_diff,
    normalize_delete_patch_ops,
)

PASS_VALUES = {"MEANING", "STRUCTURE", "SENTENCE", "WORD", "SOUND"}
KWIC_FINDING_CAP = 10
LORE_VERSION_SCAN_LIMIT = 20
KWIC_RESULT_CAP = 50

router = APIRouter(prefix="/v1")


def _validate_pass_value(pass_value: str) -> str:
    value = pass_value.strip().upper()
    if value not in PASS_VALUES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid pass value",
        )
    return value


def _get_document_or_404(session: Session, document_id: int) -> Document:
    document = crud.get_document(session, document_id)
    if not document:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    return document


def _get_version_or_404(session: Session, version_id: int) -> DocVersion:
    version = crud.get_version(session, version_id)
    if not version:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Version not found")
    return version


def _get_latest_version_or_404(session: Session, document_id: int) -> DocVersion:
    version = crud.get_latest_version(session, document_id)
    if not version:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Version not found")
    return version


def _get_analysis_or_404(session: Session, analysis_id: int) -> Analysis:
    analysis = crud.get_analysis(session, analysis_id)
    if not analysis:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis not found")
    return analysis


def _ensure_analysis_for_version(session: Session, *, version: DocVersion, lang: str) -> Analysis:
    existing = crud.get_latest_analysis_for_version(session, version.id)
    if existing:
        return existing
    payload_json = nlp.build_analysis_payload(version.text, lang)
    engine_version = nlp.build_engine_version(lang, tooling.ruleset_hash())
    analysis = crud.create_analysis(
        session,
        document_version_id=version.id,
        engine_version=engine_version,
        payload_json=payload_json,
    )
    session.commit()
    session.refresh(analysis)
    return analysis


def _finding_payload(
    *,
    start: int,
    end: int,
    token_ids: list[int],
    rule: str,
    metrics: dict[str, Any],
    observation: str,
    effect: str,
    choice: list[str],
) -> dict[str, Any]:
    return {
        "span": {"start": start, "end": end},
        "evidence": {"token_ids": token_ids, "rule": rule, "metrics": metrics},
        "explain": {
            "observation": observation,
            "effect": effect,
            "choice": choice,
        },
    }


def _finding_to_response(finding) -> FindingResponse:
    return FindingResponse(
        finding_id=finding.id,
        analysis_id=finding.analysis_id,
        pass_name=finding.pass_,
        type=finding.type,
        severity=finding.severity,
        start=finding.start,
        end=finding.end,
        payload_json=finding.payload_json,
    )


def _version_response(session: Session, version: DocVersion) -> VersionReadResponse:
    document = _get_document_or_404(session, version.document_id)
    return VersionReadResponse(
        version_id=version.id,
        document_id=version.document_id,
        parent_version_id=version.parent_version_id,
        created_at=version.created_at,
        lang=document.lang,
        text=version.text,
    )


@router.post(
    "/documents",
    response_model=DocumentCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_document(payload: DocumentCreateRequest, session: Session = Depends(get_session)):
    lang = (
        nlp.normalize_language(payload.lang)
        if payload.lang
        else nlp.detect_language(payload.text)
    )
    text = payload.text.strip()
    if not text:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Text is required",
        )
    document, version = crud.create_document_with_initial_version(session, text=text, lang=lang)
    session.commit()
    session.refresh(document)
    session.refresh(version)
    return DocumentCreateResponse(document_id=document.id, version_id=version.id)


@router.get("/documents/{document_id}", response_model=DocumentMetadataResponse)
def get_document(document_id: int, session: Session = Depends(get_session)):
    document = _get_document_or_404(session, document_id)
    latest = crud.get_latest_version(session, document.id)
    return DocumentMetadataResponse(
        document_id=document.id,
        owner_id=document.owner_id,
        lang=document.lang,
        created_at=document.created_at,
        latest_version_id=latest.id if latest else None,
    )


@router.get("/versions/{version_id}", response_model=VersionReadResponse)
def get_version(version_id: int, session: Session = Depends(get_session)):
    version = _get_version_or_404(session, version_id)
    return _version_response(session, version)


@router.post(
    "/documents/{document_id}/versions",
    response_model=DocumentVersionCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_version(
    document_id: int,
    payload: DocumentVersionCreateRequest,
    session: Session = Depends(get_session),
):
    _get_document_or_404(session, document_id)
    parent_version = _get_latest_version_or_404(session, document_id)

    if payload.text is not None:
        new_text = payload.text.strip()
        if not new_text:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Text is required",
            )
    else:
        raw_ops = [operation.model_dump() for operation in (payload.patch or [])]
        try:
            patch_ops = normalize_delete_patch_ops(raw_ops, text_length=len(parent_version.text))
        except ValueError as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(error),
            ) from error
        new_text = apply_delete_patch(parent_version.text, patch_ops, cleanup=True)

    version = crud.create_document_version(
        session,
        document_id=document_id,
        text=new_text,
        parent_version_id=parent_version.id,
    )
    session.commit()
    session.refresh(version)
    return DocumentVersionCreateResponse(version_id=version.id)


@router.post("/versions/{version_id}/analyze", response_model=AnalyzeVersionResponse)
def analyze_version(version_id: int, session: Session = Depends(get_session)):
    version = _get_version_or_404(session, version_id)
    document = _get_document_or_404(session, version.document_id)
    payload_json = nlp.build_analysis_payload(version.text, document.lang)
    engine_version = nlp.build_engine_version(document.lang, tooling.ruleset_hash())
    analysis = crud.create_analysis(
        session,
        document_version_id=version.id,
        engine_version=engine_version,
        payload_json=payload_json,
    )
    session.commit()
    session.refresh(analysis)
    return AnalyzeVersionResponse(analysis_id=analysis.id)


@router.get("/analyses/{analysis_id}", response_model=AnalysisReadResponse)
def get_analysis(analysis_id: int, session: Session = Depends(get_session)):
    analysis = _get_analysis_or_404(session, analysis_id)
    return AnalysisReadResponse(
        analysis_id=analysis.id,
        document_version_id=analysis.document_version_id,
        engine_version=analysis.engine_version,
        created_at=analysis.created_at,
        payload=analysis.payload_json,
    )


@router.get("/analyses/{analysis_id}/findings", response_model=FindingsListResponse)
def get_findings(
    analysis_id: int,
    pass_value: str = Query(..., alias="pass"),
    session: Session = Depends(get_session),
):
    _get_analysis_or_404(session, analysis_id)
    normalized_pass = _validate_pass_value(pass_value)
    findings = crud.list_findings_for_pass(session, analysis_id, normalized_pass)
    return FindingsListResponse(
        analysis_id=analysis_id,
        pass_name=normalized_pass,
        items=[_finding_to_response(finding) for finding in findings],
    )


@router.get("/analyses/{analysis_id}/tools/adverbs", response_model=AdverbToolResponse)
def tool_adverbs(analysis_id: int, session: Session = Depends(get_session)):
    analysis = _get_analysis_or_404(session, analysis_id)
    version = _get_version_or_404(session, analysis.document_version_id)
    document = _get_document_or_404(session, version.document_id)

    items: list[AdverbToolItem] = []
    for token in analysis.payload_json.get("tokens", []):
        is_adverb, source_rule = tooling.is_adverb_token(token, document.lang)
        if not is_adverb:
            continue
        kind, kind_rule = tooling.classify_adverb(str(token.get("text", "")), document.lang)
        start = int(token.get("start", 0))
        end = int(token.get("end", start))
        token_i = int(token.get("i", -1))
        payload_json = _finding_payload(
            start=start,
            end=end,
            token_ids=[token_i],
            rule=f"{source_rule}|{kind_rule}" if source_rule else kind_rule,
            metrics={"kind": kind},
            observation=f'Adverb "{token.get("text", "")}" marked as {kind}.',
            effect="Adverbs can soften or intensify tone and pacing.",
            choice=["keep for nuance", "trim for clarity", "replace with stronger verb"],
        )
        finding = crud.upsert_finding(
            session,
            analysis_id=analysis.id,
            pass_value="WORD",
            finding_type="ADVERB",
            severity="info",
            start=start,
            end=end,
            payload_json=payload_json,
        )
        items.append(
            AdverbToolItem(
                token_i=token_i,
                text=str(token.get("text", "")),
                start=start,
                end=end,
                kind=kind,
                finding_id=finding.id,
            )
        )

    session.commit()
    return AdverbToolResponse(
        analysis_id=analysis.id,
        items=sorted(items, key=lambda item: item.start),
    )


@router.post(
    "/versions/{version_id}/actions/remove_adverbs",
    response_model=RemoveAdverbsActionResponse,
)
def action_remove_adverbs(
    version_id: int,
    payload: RemoveAdverbsActionRequest,
    session: Session = Depends(get_session),
):
    version = _get_version_or_404(session, version_id)
    document = _get_document_or_404(session, version.document_id)
    analysis = _ensure_analysis_for_version(session, version=version, lang=document.lang)

    raw_patch: list[dict[str, Any]] = []
    for token in analysis.payload_json.get("tokens", []):
        is_adverb, _ = tooling.is_adverb_token(token, document.lang)
        if not is_adverb:
            continue
        start = int(token.get("start", 0))
        end = int(token.get("end", start))
        raw_patch.append({"op": "delete_span", "start": start, "end": end})

    patch = normalize_delete_patch_ops(raw_patch, text_length=len(version.text))
    new_text = apply_delete_patch(version.text, patch, cleanup=True)
    new_version = crud.create_document_version(
        session,
        document_id=document.id,
        text=new_text,
        parent_version_id=version.id,
    )
    diff = build_unified_diff(
        version.text,
        new_text,
        from_name=f"version-{version.id}",
        to_name=f"version-{new_version.id}",
    )
    constraints = payload.constraints.model_dump()
    constraints["rationale"] = (
        "Removed detected adverb spans only and applied minimal whitespace cleanup."
    )
    action = crud.create_action(
        session,
        document_version_id=version.id,
        action_type="REMOVE_ADVERBS",
        constraints_json=constraints,
        patch_json=patch,
        diff_text=diff,
        new_version_id=new_version.id,
    )
    session.commit()
    session.refresh(action)
    session.refresh(new_version)

    return RemoveAdverbsActionResponse(
        action_id=action.id,
        type=action.type,
        constraints=action.constraints_json,
        patch=action.patch_json,
        diff=action.diff_text,
        new_version_id=new_version.id,
    )


@router.get("/analyses/{analysis_id}/tools/descriptions", response_model=DescriptionToolResponse)
def tool_descriptions(analysis_id: int, session: Session = Depends(get_session)):
    analysis = _get_analysis_or_404(session, analysis_id)
    version = _get_version_or_404(session, analysis.document_version_id)
    candidates = tooling.description_candidates(analysis.payload_json, version.text)

    items: list[DescriptionToolItem] = []
    for candidate in candidates:
        start = int(candidate["start"])
        end = int(candidate["end"])
        metrics = dict(candidate.get("metrics", {}))
        metrics["kind"] = candidate["kind"]
        payload_json = _finding_payload(
            start=start,
            end=end,
            token_ids=[],
            rule=str(candidate["rule"]),
            metrics=metrics,
            observation=(
                f'Description candidate "{candidate["text"]}" detected via '
                f'{candidate["rule"]}.'
            ),
            effect="Descriptive density can improve imagery or slow sentence momentum.",
            choice=["keep image", "tighten phrase", "split sentence"],
        )
        finding = crud.upsert_finding(
            session,
            analysis_id=analysis.id,
            pass_value=str(candidate["pass_value"]),
            finding_type="DESCRIPTION",
            severity="info",
            start=start,
            end=end,
            payload_json=payload_json,
        )
        items.append(
            DescriptionToolItem(
                kind=str(candidate["kind"]),
                sentence_i=int(candidate["sentence_i"]),
                start=start,
                end=end,
                text=str(candidate["text"]),
                finding_id=finding.id,
            )
        )

    session.commit()
    return DescriptionToolResponse(analysis_id=analysis.id, items=items)


@router.get(
    "/analyses/{analysis_id}/tools/tense_pov_distance",
    response_model=TensePovDistanceResponse,
)
def tool_tense_pov_distance(analysis_id: int, session: Session = Depends(get_session)):
    analysis = _get_analysis_or_404(session, analysis_id)
    version = _get_version_or_404(session, analysis.document_version_id)
    document = _get_document_or_404(session, version.document_id)
    drift = tooling.tense_pov_drift(analysis.payload_json, version.text, document.lang)

    markers: list[TensePovSentenceMarker] = []
    for marker in drift["markers"]:
        start = int(marker["start"])
        end = int(marker["end"])
        payload_json = _finding_payload(
            start=start,
            end=end,
            token_ids=[],
            rule="tense_pov_distance",
            metrics={
                "dominant_tense": drift["dominant_tense"],
                "dominant_pov": drift["dominant_pov"],
                "sentence_tense": marker["sentence_tense"],
                "sentence_pov": marker["sentence_pov"],
                "reasons": marker["reasons"],
            },
            observation=(
                "Sentence differs from dominant tense or point-of-view pattern "
                f"({', '.join(marker['reasons'])})."
            ),
            effect="Reader perspective continuity may feel interrupted.",
            choice=["mark", "ignore", "revise tense/POV"],
        )
        finding = crud.upsert_finding(
            session,
            analysis_id=analysis.id,
            pass_value="SENTENCE",
            finding_type="TENSE_POV_DRIFT",
            severity="warn",
            start=start,
            end=end,
            payload_json=payload_json,
        )
        markers.append(
            TensePovSentenceMarker(
                sentence_i=int(marker["sentence_i"]),
                start=start,
                end=end,
                text=str(marker["text"]),
                sentence_tense=str(marker["sentence_tense"]),
                sentence_pov=str(marker["sentence_pov"]),
                reasons=list(marker["reasons"]),
                finding_id=finding.id,
            )
        )

    session.commit()
    return TensePovDistanceResponse(
        analysis_id=analysis.id,
        dominant_tense=str(drift["dominant_tense"]),
        dominant_pov=str(drift["dominant_pov"]),
        markers=markers,
    )


@router.get("/analyses/{analysis_id}/tools/kwic", response_model=KwicResponse)
def tool_kwic(
    analysis_id: int,
    term: str = Query(..., min_length=1),
    session: Session = Depends(get_session),
):
    analysis = _get_analysis_or_404(session, analysis_id)
    version = _get_version_or_404(session, analysis.document_version_id)
    matches = tooling.kwic_matches(
        analysis.payload_json,
        version.text,
        term,
        context_window=40,
        limit=KWIC_RESULT_CAP,
    )

    for match in matches[:KWIC_FINDING_CAP]:
        start = int(match["start"])
        end = int(match["end"])
        payload_json = _finding_payload(
            start=start,
            end=end,
            token_ids=[],
            rule="kwic_term_match",
            metrics={"term": term, "context_window": 40},
            observation=f'Term "{term}" appears in context window output.',
            effect="Repeated terms can signal emphasis or unwanted repetition.",
            choice=["review lines", "ignore", "revise repeated word"],
        )
        crud.upsert_finding(
            session,
            analysis_id=analysis.id,
            pass_value="WORD",
            finding_type="KWIC_MATCH",
            severity="info",
            start=start,
            end=end,
            payload_json=payload_json,
        )

    session.commit()
    return KwicResponse(term=term, matches=matches)


@router.get("/documents/{document_id}/lore/entities", response_model=LoreEntitiesResponse)
def lore_entities(document_id: int, session: Session = Depends(get_session)):
    document = _get_document_or_404(session, document_id)
    versions = crud.list_document_versions(session, document.id)
    if len(versions) > LORE_VERSION_SCAN_LIMIT:
        versions = versions[-LORE_VERSION_SCAN_LIMIT:]

    grouped: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "variants": Counter(),
            "occurrences": 0,
            "examples": [],
            "first_seen_at": datetime.max,
            "last_seen_at": datetime.min,
        }
    )

    for version in versions:
        analysis = _ensure_analysis_for_version(session, version=version, lang=document.lang)
        sentence_start_ids = tooling.sentence_start_token_ids(analysis.payload_json)
        for token in analysis.payload_json.get("tokens", []):
            if not tooling.is_propn_candidate(token, sentence_start_ids=sentence_start_ids):
                continue
            text_value = str(token.get("text", "")).strip()
            if not text_value:
                continue
            canonical = text_value.lower()
            group = grouped[canonical]
            group["variants"][text_value] += 1
            group["occurrences"] += 1
            group["first_seen_at"] = min(group["first_seen_at"], version.created_at)
            group["last_seen_at"] = max(group["last_seen_at"], version.created_at)
            if len(group["examples"]) < 5:
                group["examples"].append(
                    {
                        "version_id": version.id,
                        "analysis_id": analysis.id,
                        "span": {
                            "start": int(token.get("start", 0)),
                            "end": int(token.get("end", 0)),
                        },
                        "text": text_value,
                    }
                )

    for canonical, data in grouped.items():
        variants = [item for item, _ in data["variants"].most_common()]
        payload_json = {
            "evidence": {
                "occurrences": data["occurrences"],
                "examples": data["examples"],
            }
        }
        crud.upsert_lore_entity(
            session,
            document_id=document.id,
            kind="PROPN",
            canonical=canonical,
            variants=variants,
            first_seen_at=data["first_seen_at"],
            last_seen_at=data["last_seen_at"],
            payload_json=payload_json,
        )

    session.commit()
    entities = crud.list_lore_entities(session, document.id)
    return LoreEntitiesResponse(
        document_id=document.id,
        items=[
            LoreEntityResponse(
                entity_id=entity.id,
                document_id=entity.document_id,
                kind=entity.kind,
                canonical=entity.canonical,
                variants=entity.variants_json,
                first_seen_at=entity.first_seen_at,
                last_seen_at=entity.last_seen_at,
                payload_json=entity.payload_json,
            )
            for entity in entities
        ],
    )


@router.get("/documents/{document_id}/lore/timeline", response_model=TimelineResponse)
def lore_timeline(document_id: int, session: Session = Depends(get_session)):
    document = _get_document_or_404(session, document_id)
    versions = crud.list_document_versions(session, document.id)
    if len(versions) > LORE_VERSION_SCAN_LIMIT:
        versions = versions[-LORE_VERSION_SCAN_LIMIT:]

    for version in versions:
        markers = tooling.detect_relative_time_markers(version.text, document.lang)
        for marker in markers:
            start = int(marker["start"])
            end = int(marker["end"])
            payload_json = {
                "evidence": {
                    "version_id": version.id,
                    "span": {"start": start, "end": end},
                    "text": version.text[start:end],
                }
            }
            crud.upsert_timeline_mark(
                session,
                document_id=document.id,
                label=str(marker["label"]),
                start=start,
                end=end,
                normalized_hint_json=dict(marker["normalized_hint_json"]),
                payload_json=payload_json,
            )

    session.commit()
    marks = crud.list_timeline_marks(session, document.id)
    return TimelineResponse(
        document_id=document.id,
        items=[
            TimelineMarkResponse(
                mark_id=mark.id,
                document_id=mark.document_id,
                label=mark.label,
                start=mark.start,
                end=mark.end,
                normalized_hint_json=mark.normalized_hint_json,
                payload_json=mark.payload_json,
            )
            for mark in marks
        ],
    )


@router.post("/documents/{document_id}/voice/profile", response_model=VoiceProfileResponse)
def create_voice_profile(
    document_id: int,
    payload: VoiceProfileRequest,
    session: Session = Depends(get_session),
):
    document = _get_document_or_404(session, document_id)
    version = _get_latest_version_or_404(session, document.id)
    analysis = _ensure_analysis_for_version(session, version=version, lang=document.lang)
    profile_payload = tooling.build_voice_profile_payload(
        analysis.payload_json,
        version_id=version.id,
        analysis_id=analysis.id,
        taboo_words=payload.taboo_words,
        preferred_words=payload.preferred_words,
    )
    profile = crud.create_voice_profile(
        session,
        document_id=document.id,
        payload_json=profile_payload,
    )
    session.commit()
    session.refresh(profile)
    return VoiceProfileResponse(
        profile_id=profile.id,
        document_id=profile.document_id,
        created_at=profile.created_at,
        payload_json=profile.payload_json,
    )


@router.post("/versions/{version_id}/voice/check", response_model=VoiceCheckResponse)
def check_voice(version_id: int, session: Session = Depends(get_session)):
    version = _get_version_or_404(session, version_id)
    document = _get_document_or_404(session, version.document_id)
    profile = crud.get_latest_voice_profile(session, document.id)
    if not profile:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Voice profile not found")
    analysis = _ensure_analysis_for_version(session, version=version, lang=document.lang)
    candidates = tooling.voice_constraint_candidates(
        analysis.payload_json,
        version.text,
        profile.payload_json,
    )

    findings: list[VoiceCheckFindingResponse] = []
    for candidate in candidates:
        start = int(candidate["start"])
        end = int(candidate["end"])
        payload_json = _finding_payload(
            start=start,
            end=end,
            token_ids=[],
            rule=str(candidate["rule"]),
            metrics=dict(candidate["metrics"]),
            observation=str(candidate["observation"]),
            effect=str(candidate["effect"]),
            choice=list(candidate["choice"]),
        )
        finding = crud.upsert_finding(
            session,
            analysis_id=analysis.id,
            pass_value=str(candidate["pass_value"]),
            finding_type="VOICE_CONSTRAINT",
            severity="warn",
            start=start,
            end=end,
            payload_json=payload_json,
        )
        findings.append(
            VoiceCheckFindingResponse(
                finding_id=finding.id,
                start=start,
                end=end,
                pass_name=str(candidate["pass_value"]),
                payload_json=payload_json,
            )
        )

    session.commit()
    return VoiceCheckResponse(profile_id=profile.id, analysis_id=analysis.id, findings=findings)


@router.get("/documents/{document_id}/analysis")
def legacy_analysis(document_id: int, session: Session = Depends(get_session)):
    document = _get_document_or_404(session, document_id)
    version = _get_latest_version_or_404(session, document.id)
    analysis = _ensure_analysis_for_version(session, version=version, lang=document.lang)
    tokens = analysis.payload_json.get("tokens", [])
    adverb_count = sum(
        1 for token in tokens if tooling.is_adverb_token(token, document.lang)[0]
    )
    return {
        "document_id": document.id,
        "language": document.lang,
        "token_count": len(tokens),
        "word_count": sum(1 for token in tokens if token.get("is_alpha")),
        "sentence_count": len(analysis.payload_json.get("sentences", [])),
        "adverb_count": adverb_count,
    }


@router.get("/documents/{document_id}/adverbs")
def legacy_adverbs(document_id: int, session: Session = Depends(get_session)):
    document = _get_document_or_404(session, document_id)
    version = _get_latest_version_or_404(session, document.id)
    analysis = _ensure_analysis_for_version(session, version=version, lang=document.lang)
    items = []
    for token in analysis.payload_json.get("tokens", []):
        if tooling.is_adverb_token(token, document.lang)[0]:
            items.append(str(token.get("text", "")))
    return {
        "document_id": document.id,
        "language": document.lang,
        "count": len(items),
        "items": items,
    }


@router.post("/documents/{document_id}/actions/remove_adverbs")
def legacy_remove_adverbs(document_id: int, session: Session = Depends(get_session)):
    document = _get_document_or_404(session, document_id)
    version = _get_latest_version_or_404(session, document.id)
    result = action_remove_adverbs(
        version_id=version.id,
        payload=RemoveAdverbsActionRequest(),
        session=session,
    )
    new_version = _get_version_or_404(session, result.new_version_id)
    return {
        "document_id": document.id,
        "language": document.lang,
        "removed_count": len(result.patch),
        "updated_text": new_version.text,
    }


@router.get("/documents/{document_id}/descriptions")
def legacy_descriptions(document_id: int, session: Session = Depends(get_session)):
    document = _get_document_or_404(session, document_id)
    version = _get_latest_version_or_404(session, document.id)
    analysis = _ensure_analysis_for_version(session, version=version, lang=document.lang)
    response = tool_descriptions(analysis_id=analysis.id, session=session)
    grouped: dict[int, list[str]] = defaultdict(list)
    sentences = {int(item["i"]): item for item in analysis.payload_json.get("sentences", [])}
    for item in response.items:
        grouped[item.sentence_i].append(item.text)
    items = []
    for sentence_i, descriptors in grouped.items():
        sentence = sentences.get(sentence_i, {})
        items.append({"sentence": sentence.get("text", ""), "descriptors": descriptors})
    return {"document_id": document.id, "language": document.lang, "items": items}
