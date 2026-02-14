from __future__ import annotations

from functools import lru_cache
from typing import Any

import spacy
from langdetect import LangDetectException, detect
from spacy.language import Language

MODEL_BY_LANGUAGE = {
    "de": "de_core_news_sm",
    "en": "en_core_web_sm",
}
SUPPORTED_LANGUAGES = set(MODEL_BY_LANGUAGE)
TOOL_VERSION = "writer-mvp-tools-v1"


def normalize_language(language: str | None) -> str:
    if not language:
        return "en"
    normalized = language.lower().strip().replace("_", "-")
    prefix = normalized.split("-", maxsplit=1)[0]
    if prefix in SUPPORTED_LANGUAGES:
        return prefix
    return "en"


def detect_language(text: str) -> str:
    try:
        detected = detect(text)
    except LangDetectException:
        return "en"
    return normalize_language(detected)


@lru_cache(maxsize=4)
def load_model(language: str) -> Language:
    normalized = normalize_language(language)
    model_name = MODEL_BY_LANGUAGE[normalized]
    try:
        return spacy.load(model_name)
    except OSError:
        nlp = spacy.blank(normalized)
        if "sentencizer" not in nlp.pipe_names:
            nlp.add_pipe("sentencizer")
        return nlp


def parse_text(text: str, language: str):
    model = load_model(language)
    return model(text)


def build_engine_version(language: str, ruleset_hash: str) -> str:
    lang = normalize_language(language)
    model_name = MODEL_BY_LANGUAGE[lang]
    return f"model={model_name};spacy={spacy.__version__};ruleset_hash={ruleset_hash}"


def _morph_as_string(token: Any) -> str:
    morph_value = str(token.morph)
    if morph_value == "_":
        return ""
    return morph_value


def build_analysis_payload(text: str, language: str) -> dict[str, Any]:
    lang = normalize_language(language)
    doc = parse_text(text, lang)

    sentences: list[dict[str, Any]] = []
    sentence_by_token_i: dict[int, int] = {}
    for sentence_i, sentence in enumerate(doc.sents):
        sentences.append(
            {
                "i": sentence_i,
                "start": sentence.start_char,
                "end": sentence.end_char,
                "text": sentence.text,
            }
        )
        for token in sentence:
            sentence_by_token_i[token.i] = sentence_i

    if not sentences:
        sentences.append({"i": 0, "start": 0, "end": len(text), "text": text})
        for token in doc:
            sentence_by_token_i[token.i] = 0

    tokens: list[dict[str, Any]] = []
    for token in doc:
        tokens.append(
            {
                "i": token.i,
                "text": token.text,
                "lemma": token.lemma_,
                "pos": token.pos_,
                "tag": token.tag_,
                "dep": token.dep_,
                "head": token.head.i if token.head is not None else token.i,
                "start": token.idx,
                "end": token.idx + len(token.text),
                "morph": _morph_as_string(token),
                "token_sentence_i": sentence_by_token_i.get(token.i, 0),
                "is_alpha": bool(token.is_alpha),
                "is_stop": bool(token.is_stop),
            }
        )

    return {"lang": lang, "sentences": sentences, "tokens": tokens}
