from __future__ import annotations

import difflib
import re
from typing import Any


def normalize_delete_patch_ops(
    patch_ops: list[dict[str, Any]],
    *,
    text_length: int,
) -> list[dict[str, int | str]]:
    spans: list[tuple[int, int]] = []
    for operation in patch_ops:
        if operation.get("op") != "delete_span":
            msg = "Unsupported patch op."
            raise ValueError(msg)
        start = operation.get("start")
        end = operation.get("end")
        if not isinstance(start, int) or not isinstance(end, int):
            msg = "Patch span bounds must be integers."
            raise ValueError(msg)
        if start < 0 or end > text_length or start >= end:
            msg = "Patch span bounds are invalid."
            raise ValueError(msg)
        spans.append((start, end))

    if not spans:
        return []

    spans = sorted(set(spans), key=lambda value: (value[0], value[1]))
    merged: list[tuple[int, int]] = [spans[0]]
    for start, end in spans[1:]:
        last_start, last_end = merged[-1]
        if start <= last_end:
            merged[-1] = (last_start, max(last_end, end))
            continue
        merged.append((start, end))

    return [{"op": "delete_span", "start": start, "end": end} for start, end in merged]


def cleanup_whitespace(text: str) -> str:
    lines = [re.sub(r"[ \t]{2,}", " ", line) for line in text.splitlines()]
    cleaned = "\n".join(lines)
    cleaned = re.sub(r"\s+([,.;:!?])", r"\1", cleaned)
    cleaned = re.sub(r"([(\[{])\s+", r"\1", cleaned)
    cleaned = re.sub(r"\s+([)\]}])", r"\1", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def apply_delete_patch(
    text: str,
    patch_ops: list[dict[str, int | str]],
    *,
    cleanup: bool = True,
) -> str:
    if not patch_ops:
        return text
    cursor = 0
    chunks: list[str] = []
    for operation in patch_ops:
        start = int(operation["start"])
        end = int(operation["end"])
        chunks.append(text[cursor:start])
        cursor = end
    chunks.append(text[cursor:])
    updated = "".join(chunks)
    if cleanup:
        return cleanup_whitespace(updated)
    return updated


def build_unified_diff(old_text: str, new_text: str, *, from_name: str, to_name: str) -> str:
    diff_lines = difflib.unified_diff(
        old_text.splitlines(keepends=True),
        new_text.splitlines(keepends=True),
        fromfile=from_name,
        tofile=to_name,
    )
    return "".join(diff_lines)
