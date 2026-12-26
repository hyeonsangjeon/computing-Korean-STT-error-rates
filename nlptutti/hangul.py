"""Inspect modern Hangul substitutions along the existing CER alignment."""

import base64
import hashlib
import json
import pkgutil
from collections import Counter
from typing import Any, Counter as CounterType, Dict, Iterable, List, Mapping, Optional, Tuple

from nlptutti.alignment import align_sequences
from nlptutti.asr_metrics import (
    _calculate_error_rate,
    _measure_wer,
    _preprocess_cer_text,
    _preprocess_wer_text,
    _punctuation_policy,
    _resolve_rate_mode,
    _resolve_unicode_normalization,
)
from nlptutti.bootstrap import EditStatistics, MetricStatistics, summarize_statistics
from nlptutti.comparison import (
    TextCollection,
    _coerce_hypotheses,
    _coerce_references,
    _package_version,
)

HANGUL_SCHEMA = "nlptutti.hangul/1.0"
_PARTS = ("initial", "medial", "final")
_INITIAL = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
_MEDIAL = "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ"
_FINAL = ("", *"ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ")


def _syllable(char: str) -> Optional[Tuple[str, str, str]]:
    # Unicode 16.0, section 3.12: modern precomposed syllables only.
    if not "가" <= char <= "힣":
        return None
    stem, final = divmod(ord(char) - ord("가"), len(_FINAL))
    initial, medial = divmod(stem, len(_MEDIAL))
    return _INITIAL[initial], _MEDIAL[medial], _FINAL[final]


def _rate(counts: EditStatistics, mode: str) -> float:
    return _calculate_error_rate(
        counts.substitutions, counts.deletions, counts.insertions, counts.hits, mode
    )


def inspect_hangul(
    references: TextCollection,
    hypotheses: TextCollection,
    *,
    ids: Optional[Iterable[str]] = None,
    rm_punctuation: bool = True,
    rate_mode: str = "normalized",
    unicode_normalization: Optional[str] = None,
    include_transcripts: bool = False,
) -> Dict[str, Any]:
    """Analyze one text pair, paired iterables, or matching ID-to-text mappings.

    Only substitutions between two precomposed Hangul syllables contribute
    jamo changes. Counts are orthographic and can overlap across positions.
    Even the default report includes jamo fragments and per-item statistics.
    Raw text, original IDs and character edit tokens require explicit opt-in.
    """
    if not isinstance(include_transcripts, bool) or not isinstance(rm_punctuation, bool):
        raise TypeError("include_transcripts and rm_punctuation must be booleans")
    rate_mode = _resolve_rate_mode(rate_mode)
    norm = _resolve_unicode_normalization(unicode_normalization)
    if isinstance(references, str) and isinstance(hypotheses, str):
        references, hypotheses = [references], [hypotheses]
    item_ids, refs, keyed = _coerce_references(references, ids)
    if isinstance(hypotheses, Mapping) and not keyed and ids is None:
        raise ValueError("provide ids or use a mapping for references")
    hyps = _coerce_hypotheses(hypotheses, "hypotheses", item_ids, keyed)
    statistics: MetricStatistics = {"cer": [], "wer": []}
    changes: CounterType[Tuple[str, str, str]] = Counter()
    opportunities: CounterType[Tuple[str, str]] = Counter()
    positions = dict.fromkeys(_PARTS, 0)
    items: List[Dict[str, Any]] = []
    aligned = substitutions = 0
    for index, (ref, hyp) in enumerate(zip(refs, hyps)):
        left = _preprocess_cer_text(ref, rm_punctuation, norm)
        right = _preprocess_cer_text(hyp, rm_punctuation, norm)
        # Bound both backtrace matrices and the edit list, even if one side is empty.
        if max(len(left), len(right)) > 10_000 or (len(left) + 1) * (len(right) + 1) > 2_000_000:
            raise ValueError(f"발화 {index + 1}의 문자 정렬이 너무 큽니다. 양쪽을 같은 단위로 나누세요.")
        path = align_sequences(left, right)
        counts = Counter(edit["type"] for edit in path)
        chars = EditStatistics(counts["equal"], counts["substitute"], counts["delete"], counts["insert"])
        words = EditStatistics(*_measure_wer(
            _preprocess_wer_text(ref, rm_punctuation, norm),
            _preprocess_wer_text(hyp, rm_punctuation, norm),
        ))
        statistics["cer"].append(chars)
        statistics["wer"].append(words)
        edits: List[Dict[str, Any]] = []
        hyp_position = 0
        for op in path:
            source, target = _syllable(op["reference"]), _syllable(op["hypothesis"])
            differences = []
            if source is not None and target is not None:
                aligned += 1
                if source != target:
                    substitutions += 1
                for part, before, after in zip(_PARTS, source, target):
                    opportunities[part, before] += 1
                    if before != after:
                        positions[part] += 1
                        changes[part, before, after] += 1
                        differences.append({"position": part, "reference": before, "hypothesis": after})
            if op["type"] != "equal":
                edit: Dict[str, Any] = {
                    "type": op["type"], "reference_position": op["reference_position"],
                    "hypothesis_position": hyp_position, "changes": differences,
                }
                if include_transcripts:
                    edit.update(reference=op["reference"], hypothesis=op["hypothesis"])
                edits.append(edit)
            if op["type"] != "delete":
                hyp_position += 1
        row: Dict[str, Any] = {
            "number": index + 1, "cer": _rate(chars, rate_mode),
            "wer": _rate(words, rate_mode), "edits": edits,
        }
        if include_transcripts:
            row.update(id=item_ids[index] if keyed or ids is not None else str(index + 1),
                       reference=ref, hypothesis=hyp, processed_reference=left, processed_hypothesis=right)
        items.append(row)

    confusions = [
        {"position": part, "reference": before, "hypothesis": after, "count": count,
         "aligned_reference_count": opportunities[part, before]}
        for (part, before, after), count in sorted(
            changes.items(), key=lambda pair: (-pair[1], _PARTS.index(pair[0][0]), pair[0][1:])
        )
    ]
    metrics = summarize_statistics(statistics, rate_mode)
    return {
        "schema": HANGUL_SCHEMA,
        "evaluator": {"name": "nlptutti", "version": _package_version()},
        "options": {"rate_mode": rate_mode, "unicode_normalization": norm,
                    "rm_punctuation": rm_punctuation, "punctuation_policy": _punctuation_policy(rm_punctuation),
                    "include_transcripts": include_transcripts},
        "metrics": metrics,
        "summary": {
            "utterances": len(items), "aligned_hangul_pairs": aligned,
            "hangul_substitutions": substitutions,
            "other_substitutions": metrics["cer"]["substitutions"] - substitutions,
            "changed_positions": positions,
        },
        "confusions": confusions,
        "items": items,
    }


def render_hangul_html(report: Mapping[str, Any]) -> str:
    """Return a standalone HTML document embedding the entire inspection report."""
    if report.get("schema") != HANGUL_SCHEMA:
        raise ValueError("expected a report from inspect_hangul()")
    template = pkgutil.get_data("nlptutti", "hangul.html")
    if template is None:
        raise ValueError("installed Hangul report template is missing")
    # JSON resides in a raw-text script element. A literal '<' could end it.
    data = json.dumps(report, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True)
    data = data.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    page = template.decode("utf-8").replace("\r\n", "\n")
    script = page.split("<script>", 1)[1].split("</script>", 1)[0]
    digest = base64.b64encode(hashlib.sha256(script.encode("utf-8")).digest()).decode("ascii")
    return page.replace("{{SCRIPT_HASH}}", digest).replace("{{REPORT_JSON}}", data)
