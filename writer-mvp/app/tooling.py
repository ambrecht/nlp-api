from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from typing import Any

from app.nlp import TOOL_VERSION

ADVERB_CLASSIFIERS = {
    "en": {
        "intensifier": {
            "absolutely",
            "completely",
            "deeply",
            "extremely",
            "highly",
            "really",
            "so",
            "too",
            "totally",
            "very",
        },
        "stance": {
            "apparently",
            "certainly",
            "clearly",
            "definitely",
            "frankly",
            "honestly",
            "maybe",
            "obviously",
            "perhaps",
            "probably",
        },
        "manner": {
            "boldly",
            "calmly",
            "carefully",
            "gently",
            "quickly",
            "quietly",
            "slowly",
            "softly",
            "urgently",
            "warmly",
        },
    },
    "de": {
        "intensifier": {
            "äußerst",
            "besonders",
            "echt",
            "enorm",
            "extrem",
            "sehr",
            "total",
            "ungemein",
            "völlig",
            "ziemlich",
        },
        "stance": {
            "anscheinend",
            "definitiv",
            "ehrlich",
            "eindeutig",
            "offenbar",
            "offensichtlich",
            "sicherlich",
            "vielleicht",
            "vermutlich",
            "wahrscheinlich",
        },
        "manner": {
            "behutsam",
            "deutlich",
            "langsam",
            "leise",
            "präzise",
            "ruhig",
            "schnell",
            "sorgfältig",
            "vorsichtig",
            "zögerlich",
        },
    },
}

RELATIVE_TIME_MARKERS = {
    "en": {
        "today": {"kind": "RELATIVE_DAY", "value": "0"},
        "tomorrow": {"kind": "RELATIVE_DAY", "value": "+1"},
        "yesterday": {"kind": "RELATIVE_DAY", "value": "-1"},
        "next day": {"kind": "RELATIVE_DAY", "value": "+1"},
        "last night": {"kind": "RELATIVE_DAY", "value": "-1"},
        "tonight": {"kind": "RELATIVE_DAY", "value": "0"},
        "later": {"kind": "RELATIVE_SHIFT", "value": "+"},
        "earlier": {"kind": "RELATIVE_SHIFT", "value": "-"},
    },
    "de": {
        "heute": {"kind": "RELATIVE_DAY", "value": "0"},
        "morgen": {"kind": "RELATIVE_DAY", "value": "+1"},
        "gestern": {"kind": "RELATIVE_DAY", "value": "-1"},
        "nächsten tag": {"kind": "RELATIVE_DAY", "value": "+1"},
        "letzte nacht": {"kind": "RELATIVE_DAY", "value": "-1"},
        "später": {"kind": "RELATIVE_SHIFT", "value": "+"},
        "früher": {"kind": "RELATIVE_SHIFT", "value": "-"},
    },
}

POV_MARKERS = {
    "en": {
        "first": {"i", "we", "me", "us", "my", "our", "mine", "ours"},
        "second": {"you", "your", "yours"},
        "third": {"he", "she", "they", "him", "her", "them", "his", "hers", "their", "theirs"},
    },
    "de": {
        "first": {"ich", "wir"},
        "second": {"du", "ihr"},
        "third": {"er", "sie", "es"},
    },
}

CAPITALIZED_NON_PROPN = {
    "A",
    "An",
    "And",
    "Das",
    "Der",
    "Die",
    "Ein",
    "Eine",
    "Es",
    "I",
    "Ich",
    "The",
    "Und",
    "Wir",
}


def ruleset_hash() -> str:
    def to_jsonable(value: Any) -> Any:
        if isinstance(value, set):
            return sorted(value)
        if isinstance(value, dict):
            return {key: to_jsonable(item) for key, item in value.items()}
        if isinstance(value, list | tuple):
            return [to_jsonable(item) for item in value]
        return value

    payload = {
        "tool_version": TOOL_VERSION,
        "adverb_classifiers": ADVERB_CLASSIFIERS,
        "relative_time_markers": RELATIVE_TIME_MARKERS,
        "pov_markers": POV_MARKERS,
    }
    serialized = json.dumps(to_jsonable(payload), ensure_ascii=True, sort_keys=True)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _adverb_lexical_hit(token_text: str, language: str) -> bool:
    word = token_text.lower()
    if any(word in values for values in ADVERB_CLASSIFIERS[language].values()):
        return True
    if language == "en" and word.endswith("ly"):
        return True
    if language == "de" and (word.endswith("weise") or word.endswith("erweise")):
        return True
    return False


def is_adverb_token(token: dict[str, Any], language: str) -> tuple[bool, str]:
    pos = (token.get("pos") or "").upper()
    if pos == "ADV":
        return True, "pos_adv"
    text = str(token.get("text", ""))
    if _adverb_lexical_hit(text, language):
        return True, "lexical_fallback"
    lemma = str(token.get("lemma", ""))
    if lemma and _adverb_lexical_hit(lemma, language):
        return True, "lemma_fallback"
    return False, ""


def classify_adverb(text: str, language: str) -> tuple[str, str]:
    word = text.lower()
    for kind, values in ADVERB_CLASSIFIERS[language].items():
        if word in values:
            return kind, f"list:{kind}"
    if language == "en" and word.endswith("ly"):
        return "manner", "suffix:ly"
    if language == "de" and (word.endswith("weise") or word.endswith("erweise")):
        return "manner", "suffix:weise"
    return "other", "fallback:other"


def sentence_token_groups(payload: dict[str, Any]) -> dict[int, list[dict[str, Any]]]:
    grouped: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for token in payload.get("tokens", []):
        sentence_i = int(token.get("token_sentence_i", 0))
        grouped[sentence_i].append(token)
    return grouped


def description_candidates(payload: dict[str, Any], text: str) -> list[dict[str, Any]]:
    tokens = payload.get("tokens", [])
    grouped_tokens = sentence_token_groups(payload)
    candidates: list[dict[str, Any]] = []
    seen: set[tuple[str, int, int]] = set()

    def add_candidate(entry: dict[str, Any]) -> None:
        key = (entry["kind"], entry["start"], entry["end"])
        if key in seen:
            return
        seen.add(key)
        candidates.append(entry)

    for token in tokens:
        dep = (token.get("dep") or "").lower()
        pos = (token.get("pos") or "").upper()
        start = int(token.get("start", 0))
        end = int(token.get("end", 0))
        sentence_i = int(token.get("token_sentence_i", 0))
        if pos == "ADJ" and dep in {"amod", "acomp"}:
            add_candidate(
                {
                    "kind": "adj_modifier",
                    "start": start,
                    "end": end,
                    "sentence_i": sentence_i,
                    "text": text[start:end],
                    "rule": "adj_amod_or_acomp",
                    "metrics": {"approximate": False},
                    "pass_value": "WORD",
                }
            )

    punctuation = {".", ",", ";", ":", "!", "?"}
    for sentence_i, sentence_tokens in grouped_tokens.items():
        for idx, token in enumerate(sentence_tokens):
            dep = (token.get("dep") or "").lower()
            pos = (token.get("pos") or "").upper()
            if pos != "ADP" and dep not in {"prep", "case"}:
                continue
            span_start = int(token.get("start", 0))
            span_end = int(token.get("end", 0))
            token_count = 1
            for next_token in sentence_tokens[idx + 1 :]:
                token_text = str(next_token.get("text", ""))
                if token_text in punctuation or (next_token.get("pos") or "").upper() == "PUNCT":
                    break
                span_end = int(next_token.get("end", span_end))
                token_count += 1
            add_candidate(
                {
                    "kind": "pp_candidate",
                    "start": span_start,
                    "end": span_end,
                    "sentence_i": sentence_i,
                    "text": text[span_start:span_end],
                    "rule": "prep_or_case_until_boundary",
                    "metrics": {"approximate": True, "token_window": token_count},
                    "pass_value": "SENTENCE",
                }
            )

    for sentence_i, sentence_tokens in grouped_tokens.items():
        for idx, token in enumerate(sentence_tokens):
            dep = (token.get("dep") or "").lower()
            if dep not in {"relcl", "rcmod"}:
                continue
            span_start = int(token.get("start", 0))
            span_end = int(token.get("end", 0))
            token_count = 1
            for next_token in sentence_tokens[idx + 1 : idx + 9]:
                token_text = str(next_token.get("text", ""))
                if token_text in punctuation or (next_token.get("pos") or "").upper() == "PUNCT":
                    break
                span_end = int(next_token.get("end", span_end))
                token_count += 1
            add_candidate(
                {
                    "kind": "relative_clause_candidate",
                    "start": span_start,
                    "end": span_end,
                    "sentence_i": sentence_i,
                    "text": text[span_start:span_end],
                    "rule": "relcl_rcmod_window",
                    "metrics": {"approximate": True, "token_window": token_count},
                    "pass_value": "SENTENCE",
                }
            )

    return sorted(candidates, key=lambda row: (row["start"], row["end"], row["kind"]))


def _dominant_label(counter: Counter[str]) -> str:
    if not counter:
        return "unknown"
    label, value = counter.most_common(1)[0]
    if value <= 0:
        return "unknown"
    return label


def _infer_tense(token: dict[str, Any]) -> str:
    pos = str(token.get("pos", "")).upper()
    if pos not in {"VERB", "AUX"}:
        return "unknown"
    morph = str(token.get("morph", ""))
    tag = str(token.get("tag", "")).upper()
    if "Tense=Past" in morph or tag in {"VBD", "VBN", "VVPP"}:
        return "past"
    if "Tense=Pres" in morph or tag in {"VB", "VBP", "VBZ", "VAFIN", "VVFIN"}:
        return "present"
    return "unknown"


def _infer_pov(token: dict[str, Any], language: str) -> str:
    text = str(token.get("text", ""))
    lowered = text.lower()
    if language == "de" and text == "Sie":
        return "second"
    for pov_label, markers in POV_MARKERS[language].items():
        if lowered in markers:
            return pov_label
    return "unknown"


def tense_pov_drift(payload: dict[str, Any], text: str, language: str) -> dict[str, Any]:
    grouped_tokens = sentence_token_groups(payload)
    sentence_index = {int(item["i"]): item for item in payload.get("sentences", [])}

    doc_tense_counter: Counter[str] = Counter()
    doc_pov_counter: Counter[str] = Counter()
    for token in payload.get("tokens", []):
        tense = _infer_tense(token)
        if tense != "unknown":
            doc_tense_counter[tense] += 1
        pov = _infer_pov(token, language)
        if pov != "unknown":
            doc_pov_counter[pov] += 1

    dominant_tense = _dominant_label(doc_tense_counter)
    dominant_pov = _dominant_label(doc_pov_counter)

    markers: list[dict[str, Any]] = []
    for sentence_i, tokens in grouped_tokens.items():
        sentence_tense_counter: Counter[str] = Counter()
        sentence_pov_counter: Counter[str] = Counter()
        for token in tokens:
            tense = _infer_tense(token)
            if tense != "unknown":
                sentence_tense_counter[tense] += 1
            pov = _infer_pov(token, language)
            if pov != "unknown":
                sentence_pov_counter[pov] += 1

        sentence_tense = _dominant_label(sentence_tense_counter)
        sentence_pov = _dominant_label(sentence_pov_counter)
        reasons: list[str] = []
        if (
            dominant_tense != "unknown"
            and sentence_tense != "unknown"
            and sentence_tense != dominant_tense
        ):
            reasons.append("tense_drift")
        if dominant_pov != "unknown" and sentence_pov != "unknown" and sentence_pov != dominant_pov:
            reasons.append("pov_drift")
        if not reasons:
            continue

        sentence = sentence_index.get(sentence_i, {})
        start = int(sentence.get("start", 0))
        end = int(sentence.get("end", 0))
        markers.append(
            {
                "sentence_i": sentence_i,
                "start": start,
                "end": end,
                "text": text[start:end],
                "sentence_tense": sentence_tense,
                "sentence_pov": sentence_pov,
                "reasons": reasons,
            }
        )

    return {
        "dominant_tense": dominant_tense,
        "dominant_pov": dominant_pov,
        "markers": sorted(markers, key=lambda row: row["sentence_i"]),
    }


def _sentence_index_for_offset(sentences: list[dict[str, Any]], start: int) -> int:
    for sentence in sentences:
        sentence_start = int(sentence.get("start", 0))
        sentence_end = int(sentence.get("end", 0))
        if sentence_start <= start < sentence_end:
            return int(sentence.get("i", 0))
    return 0


def kwic_matches(
    payload: dict[str, Any],
    text: str,
    term: str,
    *,
    context_window: int = 40,
    limit: int = 50,
) -> list[dict[str, Any]]:
    clean_term = term.strip()
    if not clean_term:
        return []
    lowered_term = clean_term.lower()
    sentences = payload.get("sentences", [])
    token_matches: list[dict[str, Any]] = []

    for token in payload.get("tokens", []):
        text_match = str(token.get("text", "")).lower() == lowered_term
        lemma_match = str(token.get("lemma", "")).lower() == lowered_term
        if not text_match and not lemma_match:
            continue
        token_matches.append(
            {
                "start": int(token.get("start", 0)),
                "end": int(token.get("end", 0)),
                "sentence_i": int(token.get("token_sentence_i", 0)),
            }
        )

    if not token_matches:
        pattern = re.compile(re.escape(clean_term), flags=re.IGNORECASE)
        for match in pattern.finditer(text):
            token_matches.append(
                {
                    "start": match.start(),
                    "end": match.end(),
                    "sentence_i": _sentence_index_for_offset(sentences, match.start()),
                }
            )

    dedup: dict[tuple[int, int], dict[str, Any]] = {}
    for row in token_matches:
        dedup[(row["start"], row["end"])] = row

    matches: list[dict[str, Any]] = []
    for row in sorted(dedup.values(), key=lambda value: (value["start"], value["end"]))[:limit]:
        start = row["start"]
        end = row["end"]
        matches.append(
            {
                "start": start,
                "end": end,
                "left": text[max(0, start - context_window) : start],
                "match": text[start:end],
                "right": text[end : min(len(text), end + context_window)],
                "sentence_i": row["sentence_i"],
                "context_window": context_window,
            }
        )
    return matches


def detect_relative_time_markers(text: str, language: str) -> list[dict[str, Any]]:
    matches: list[dict[str, Any]] = []
    for label, normalized_hint in RELATIVE_TIME_MARKERS[language].items():
        pattern = re.compile(rf"\b{re.escape(label)}\b", flags=re.IGNORECASE)
        for match in pattern.finditer(text):
            matches.append(
                {
                    "label": match.group(0),
                    "start": match.start(),
                    "end": match.end(),
                    "normalized_hint_json": dict(normalized_hint),
                }
            )
    return sorted(matches, key=lambda row: (row["start"], row["end"], row["label"].lower()))


def sentence_start_token_ids(payload: dict[str, Any]) -> set[int]:
    start_offsets = {int(sentence.get("start", -1)) for sentence in payload.get("sentences", [])}
    return {
        int(token.get("i", -1))
        for token in payload.get("tokens", [])
        if int(token.get("start", -2)) in start_offsets
    }


def is_propn_candidate(token: dict[str, Any], *, sentence_start_ids: set[int]) -> bool:
    pos = str(token.get("pos", "")).upper()
    if pos == "PROPN":
        return True
    token_i = int(token.get("i", -1))
    text = str(token.get("text", ""))
    if token_i in sentence_start_ids:
        return False
    if not text.isalpha() or len(text) < 2:
        return False
    if not text[0].isupper():
        return False
    if text in CAPITALIZED_NON_PROPN:
        return False
    return True


def percentile(values: list[int], pct: float) -> float:
    if not values:
        return 0.0
    if len(values) == 1:
        return float(values[0])
    ordered = sorted(values)
    rank = (len(ordered) - 1) * pct
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return float(ordered[low])
    weight = rank - low
    return float(ordered[low] * (1 - weight) + ordered[high] * weight)


def build_voice_profile_payload(
    payload: dict[str, Any],
    *,
    version_id: int,
    analysis_id: int,
    taboo_words: list[str] | None = None,
    preferred_words: list[str] | None = None,
) -> dict[str, Any]:
    grouped = sentence_token_groups(payload)
    sentence_lengths = [
        sum(1 for token in tokens if token.get("is_alpha"))
        for tokens in grouped.values()
    ]
    alpha_tokens = [token for token in payload.get("tokens", []) if token.get("is_alpha")]
    token_lengths = [len(str(token.get("text", ""))) for token in alpha_tokens]
    avg_token_length = sum(token_lengths) / len(token_lengths) if token_lengths else 0.0

    frequency: Counter[str] = Counter()
    for token in alpha_tokens:
        if token.get("is_stop"):
            continue
        lemma = str(token.get("lemma", "")).lower().strip()
        text_value = str(token.get("text", "")).lower().strip()
        key = lemma or text_value
        if key:
            frequency[key] += 1

    taboo = sorted({word.lower().strip() for word in (taboo_words or []) if word.strip()})
    preferred = sorted({word.lower().strip() for word in (preferred_words or []) if word.strip()})
    sentence_min = min(sentence_lengths) if sentence_lengths else 0
    sentence_mean = (sum(sentence_lengths) / len(sentence_lengths)) if sentence_lengths else 0.0
    sentence_p95 = percentile(sentence_lengths, 0.95) if sentence_lengths else 0.0
    return {
        "source_version_id": version_id,
        "source_analysis_id": analysis_id,
        "sentence_length": {
            "min": sentence_min,
            "mean": round(sentence_mean, 3),
            "p95": round(sentence_p95, 3),
        },
        "avg_token_length": round(avg_token_length, 3),
        "top_terms": [{"term": term, "count": count} for term, count in frequency.most_common(12)],
        "taboo_words": taboo,
        "preferred_words": preferred,
    }


def voice_constraint_candidates(
    payload: dict[str, Any],
    text: str,
    profile_payload: dict[str, Any],
) -> list[dict[str, Any]]:
    grouped = sentence_token_groups(payload)
    sentences = {int(item["i"]): item for item in payload.get("sentences", [])}
    sentence_spec = profile_payload.get("sentence_length", {})
    lower_bound = float(sentence_spec.get("min", 0.0))
    upper_bound = float(sentence_spec.get("p95", 0.0))
    if upper_bound < lower_bound:
        upper_bound = lower_bound

    taboo_words = {item.lower() for item in profile_payload.get("taboo_words", [])}
    preferred_words = {item.lower() for item in profile_payload.get("preferred_words", [])}
    findings: list[dict[str, Any]] = []

    for sentence_i, tokens in grouped.items():
        sentence_len = sum(1 for token in tokens if token.get("is_alpha"))
        if lower_bound <= sentence_len <= upper_bound:
            continue
        sentence = sentences.get(sentence_i, {})
        start = int(sentence.get("start", 0))
        end = int(sentence.get("end", 0))
        findings.append(
            {
                "pass_value": "SENTENCE",
                "start": start,
                "end": end,
                "rule": "sentence_length_band",
                "metrics": {
                    "sentence_length": sentence_len,
                    "allowed_min": lower_bound,
                    "allowed_max": upper_bound,
                },
                "observation": (
                    "Sentence length is outside the current profile band "
                    f"({lower_bound:g} to {upper_bound:g} tokens)."
                ),
                "effect": "Pacing may feel inconsistent with the established voice profile.",
                "choice": ["keep contrast", "shorten or expand sentence", "ignore"],
            }
        )

    for token in payload.get("tokens", []):
        text_value = str(token.get("text", ""))
        if text_value.lower() not in taboo_words:
            continue
        start = int(token.get("start", 0))
        end = int(token.get("end", start))
        findings.append(
            {
                "pass_value": "WORD",
                "start": start,
                "end": end,
                "rule": "taboo_words",
                "metrics": {"token": text_value},
                "observation": f'Word "{text_value}" is in the taboo list.',
                "effect": "Using taboo terms can shift perceived voice consistency.",
                "choice": ["replace term", "keep intentional usage", "ignore"],
            }
        )

    if preferred_words:
        observed = {str(token.get("lemma", "")).lower() for token in payload.get("tokens", [])}
        observed |= {str(token.get("text", "")).lower() for token in payload.get("tokens", [])}
        missing = sorted(word for word in preferred_words if word not in observed)
        if missing:
            first_sentence = payload.get("sentences", [{}])[0]
            start = int(first_sentence.get("start", 0))
            end = int(first_sentence.get("end", min(len(text), max(1, len(text)))))
            findings.append(
                {
                    "pass_value": "SENTENCE",
                    "start": start,
                    "end": end,
                    "rule": "preferred_words_presence",
                    "metrics": {"missing_preferred_words": missing[:5]},
                    "observation": "Preferred vocabulary from the profile is underrepresented.",
                    "effect": "Lexical signature can drift away from the preferred voice.",
                    "choice": ["introduce preferred terms", "keep current diction", "ignore"],
                }
            )

    return findings
