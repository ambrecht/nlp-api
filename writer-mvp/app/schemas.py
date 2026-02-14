from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

PASS_VALUES = {"MEANING", "STRUCTURE", "SENTENCE", "WORD", "SOUND"}
SEVERITY_VALUES = {"info", "warn", "error"}


class DocumentCreateRequest(BaseModel):
    text: str = Field(min_length=1)
    lang: str | None = Field(default=None, min_length=2, max_length=16)


class DocumentCreateResponse(BaseModel):
    document_id: int
    version_id: int


class DocumentMetadataResponse(BaseModel):
    document_id: int
    owner_id: int | None
    lang: str
    created_at: datetime
    latest_version_id: int | None


class VersionReadResponse(BaseModel):
    version_id: int
    document_id: int
    parent_version_id: int | None
    created_at: datetime
    lang: str
    text: str


class DeleteSpanPatchOp(BaseModel):
    op: Literal["delete_span"]
    start: int = Field(ge=0)
    end: int = Field(gt=0)


class DocumentVersionCreateRequest(BaseModel):
    text: str | None = None
    patch: list[DeleteSpanPatchOp] | None = None

    @model_validator(mode="after")
    def validate_mode(self) -> "DocumentVersionCreateRequest":
        has_text = self.text is not None
        has_patch = self.patch is not None
        if has_text == has_patch:
            msg = "Provide exactly one of 'text' or 'patch'."
            raise ValueError(msg)
        return self


class DocumentVersionCreateResponse(BaseModel):
    version_id: int


class AnalyzeVersionResponse(BaseModel):
    analysis_id: int


class AnalysisReadResponse(BaseModel):
    analysis_id: int
    document_version_id: int
    engine_version: str
    created_at: datetime
    payload: dict[str, Any]


class FindingResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    finding_id: int
    analysis_id: int
    pass_name: str = Field(alias="pass")
    type: str
    severity: str
    start: int
    end: int
    payload_json: dict[str, Any]


class FindingsListResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    analysis_id: int
    pass_name: str = Field(alias="pass")
    items: list[FindingResponse]


class AdverbToolItem(BaseModel):
    token_i: int
    text: str
    start: int
    end: int
    kind: str
    finding_id: int


class AdverbToolResponse(BaseModel):
    analysis_id: int
    items: list[AdverbToolItem]


class ActionConstraints(BaseModel):
    voice_lock: bool = False
    no_new_facts: bool = False


class RemoveAdverbsActionRequest(BaseModel):
    constraints: ActionConstraints = Field(default_factory=ActionConstraints)


class RemoveAdverbsActionResponse(BaseModel):
    action_id: int
    type: str
    constraints: dict[str, Any]
    patch: list[dict[str, Any]]
    diff: str
    new_version_id: int


class DescriptionToolItem(BaseModel):
    kind: str
    sentence_i: int
    start: int
    end: int
    text: str
    finding_id: int


class DescriptionToolResponse(BaseModel):
    analysis_id: int
    items: list[DescriptionToolItem]


class TensePovSentenceMarker(BaseModel):
    sentence_i: int
    start: int
    end: int
    text: str
    sentence_tense: str
    sentence_pov: str
    reasons: list[str]
    finding_id: int


class TensePovDistanceResponse(BaseModel):
    analysis_id: int
    dominant_tense: str
    dominant_pov: str
    markers: list[TensePovSentenceMarker]


class KwicMatch(BaseModel):
    start: int
    end: int
    left: str
    match: str
    right: str
    sentence_i: int
    context_window: int


class KwicResponse(BaseModel):
    term: str
    matches: list[KwicMatch]


class LoreEntityResponse(BaseModel):
    entity_id: int
    document_id: int
    kind: str
    canonical: str
    variants: list[str]
    first_seen_at: datetime
    last_seen_at: datetime
    payload_json: dict[str, Any] | None


class LoreEntitiesResponse(BaseModel):
    document_id: int
    items: list[LoreEntityResponse]


class TimelineMarkResponse(BaseModel):
    mark_id: int
    document_id: int
    label: str
    start: int
    end: int
    normalized_hint_json: dict[str, Any]
    payload_json: dict[str, Any] | None


class TimelineResponse(BaseModel):
    document_id: int
    items: list[TimelineMarkResponse]


class VoiceProfileRequest(BaseModel):
    taboo_words: list[str] = Field(default_factory=list)
    preferred_words: list[str] = Field(default_factory=list)


class VoiceProfileResponse(BaseModel):
    profile_id: int
    document_id: int
    created_at: datetime
    payload_json: dict[str, Any]


class VoiceCheckFindingResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    finding_id: int
    start: int
    end: int
    pass_name: str = Field(alias="pass")
    payload_json: dict[str, Any]


class VoiceCheckResponse(BaseModel):
    profile_id: int
    analysis_id: int
    findings: list[VoiceCheckFindingResponse]
