import base64
import hashlib
import itertools
import json
import re
import unicodedata
from pathlib import Path
from unittest.mock import patch

import pytest

import nlptutti as nt
from nlptutti import hangul
from nlptutti.cli import main


def embedded(page):
    data = page.split('<script id="report" type="application/json">', 1)[1].split("</script>", 1)[0]
    return json.loads(data)


def test_all_modern_syllables_have_correct_parts():
    # Compare to Unicode names, including compound vowels and final clusters.
    for code in range(0xAC00, 0xD7A4):
        char = chr(code)
        initial, medial, final = hangul._syllable(char)
        parts = unicodedata.normalize("NFD", char)
        assert len(parts) == (3 if final else 2)
        for jamo, glyph in zip(parts, (initial, medial, final)):
            assert unicodedata.name(jamo).split()[-1] == unicodedata.name(glyph).split()[-1]
    for char in ("", "ㄱ", "ᄀ", "ᅡ", "\ud7a4", "A", "1", "\U0001f603"):
        assert hangul._syllable(char) is None


def test_count_positions_without_multiplying_cer():
    report = nt.inspect_hangul("밤 불 배 꽃", "밥 풀 베 곳")
    assert report["schema"] == nt.HANGUL_SCHEMA == "nlptutti.hangul/1.0"
    assert report["summary"] == {
        "utterances": 1, "aligned_hangul_pairs": 4, "hangul_substitutions": 4,
        "other_substitutions": 0, "changed_positions": {"initial": 2, "medial": 1, "final": 2},
    }
    assert report["metrics"]["cer"]["substitutions"] == 4
    assert report["items"][0]["edits"][-1]["changes"] == [
        {"position": "initial", "reference": "ㄲ", "hypothesis": "ㄱ"},
        {"position": "final", "reference": "ㅊ", "hypothesis": "ㅅ"},
    ]
    assert len(report["confusions"]) == 5
    assert nt.inspect_hangul("강", "빛")["summary"]["changed_positions"] == {
        "initial": 1, "medial": 1, "final": 1,
    }


def test_direction_denominators_and_top_confusions_are_deterministic():
    report = nt.inspect_hangul(["밤", "밤", "잠", "밤", "밤", "밥", "밤"],
                               ["밥", "밥", "잡", "밤", "방", "밤", "X"])
    assert report["summary"]["other_substitutions"] == 1
    assert report["summary"]["aligned_hangul_pairs"] == 6
    assert report["confusions"] == [
        {"position": "final", "reference": "ㅁ", "hypothesis": "ㅂ", "count": 3, "aligned_reference_count": 5},
        {"position": "final", "reference": "ㅁ", "hypothesis": "ㅇ", "count": 1, "aligned_reference_count": 5},
        {"position": "final", "reference": "ㅂ", "hypothesis": "ㅁ", "count": 1, "aligned_reference_count": 1},
    ]


def test_absent_final_is_distinct_from_character_insert_or_delete():
    report = nt.inspect_hangul(["강", "가", "강", "", "ABC", "ㄱ"], ["가", "강", "", "강", "ADC", "ㄴ"])
    assert report["confusions"] == [
        {"position": "final", "reference": "", "hypothesis": "ㅇ", "count": 1, "aligned_reference_count": 1},
        {"position": "final", "reference": "ㅇ", "hypothesis": "", "count": 1, "aligned_reference_count": 1},
    ]
    assert report["summary"]["other_substitutions"] == 2
    assert report["metrics"]["cer"]["insertions"] == report["metrics"]["cer"]["deletions"] == 1
    assert all(item["edits"][0]["changes"] == [] for item in report["items"][2:])


def test_normalization_is_explicit_and_jamo_do_not_get_recombined():
    decomposed = unicodedata.normalize("NFD", "밤")
    assert not nt.inspect_hangul(decomposed, "밥")["confusions"]
    assert not nt.inspect_hangul("밤", "밥", unicode_normalization="NFD")["confusions"]
    report = nt.inspect_hangul(decomposed, "밥", unicode_normalization="nfc")
    assert report["options"]["unicode_normalization"] == "NFC"
    assert report["confusions"][0]["reference"] == "ㅁ"


@pytest.mark.parametrize("mode,norm,remove", list(itertools.product(
    ("normalized", "standard"), (None, "NFC", "NFD", "NFKC", "NFKD"), (True, False)
)))
def test_official_scores_and_offsets_are_preserved(mode, norm, remove):
    refs = ["", "", "밤", "부산 바다", "3.5만 원", "가나", "첫 가", "너!", "😀a가", "가", "１．５", "가\u00a0나"]
    hyps = ["", "하나 둘", "", "부산바다", "35만 원", "나가", "난 첫 카", "너?", "a가", "ㅏ", "1.5", "가나"]
    options = dict(rate_mode=mode, unicode_normalization=norm, rm_punctuation=remove)
    with patch.object(hangul, "align_sequences", wraps=hangul.align_sequences) as align:
        report = nt.inspect_hangul(iter(refs), iter(hyps), include_transcripts=True, **options)
    assert align.call_count == len(refs)
    corpus = nt.evaluate_corpus(refs, hyps, include_items=True, **options)
    assert report["metrics"] == {key: corpus[key] for key in ("cer", "wer", "crr")}
    for item, expected in zip(report["items"], corpus["items"]):
        assert item["cer"] == expected["cer"] and item["wer"] == expected["wer"]
        explanation = nt.explain_errors(item["reference"], item["hypothesis"], **options)
        assert item["processed_reference"] == explanation["processed_reference"]
        assert item["processed_hypothesis"] == explanation["processed_hypothesis"]
        edits = iter(item["edits"])
        i = j = 0
        for op in explanation["alignment"]:
            if op["type"] != "equal":
                edit = next(edits)
                assert {key: edit[key] for key in op} == op
                assert (edit["reference_position"], edit["hypothesis_position"]) == (i, j)
            i += bool(op["reference"])
            j += bool(op["hypothesis"])
        assert next(edits, None) is None


def test_default_excludes_text_ids_and_edit_tokens_from_json_and_html():
    refs = {"private-id-2": "비공개 문장", "private-id-1": "고객X 밤"}
    hyps = {"private-id-1": "고객Y 밥", "private-id-2": "비공개 문장"}
    report = nt.inspect_hangul(refs, hyps)
    assert report["items"][0]["number"] == 1
    assert not report["options"]["include_transcripts"]
    assert "ㅁ" in json.dumps(report, ensure_ascii=False)
    for item in report["items"]:
        assert not {"id", "reference", "hypothesis", "processed_reference", "processed_hypothesis"} & item.keys()
        for edit in item["edits"]:
            assert not {"reference", "hypothesis"} & edit.keys()
    page = nt.render_hangul_html(report)
    assert embedded(page) == report
    for private in ("private-id", "비공개", "고객", "밤", "밥"):
        assert private not in page
    detailed = nt.inspect_hangul(refs, hyps, include_transcripts=True)
    assert [row["id"] for row in detailed["items"]] == sorted(refs)
    assert detailed["metrics"] == report["metrics"]
    assert detailed["confusions"] == report["confusions"]


def test_html_is_offline_deterministic_and_inert():
    payload = '</script><img src=x onerror="window.bad=1"><script>bad()</script> & {{REPORT_JSON}}'
    report = nt.inspect_hangul({payload: payload}, {payload: "다음"}, include_transcripts=True)
    page = nt.render_hangul_html(report)
    assert page == nt.render_hangul_html(report)
    assert embedded(page) == report
    assert "<img" not in page and page.count("</script>") == 2
    assert "innerHTML" not in page and "default-src 'none'" in page
    script = page.split("<script>")[1].split("</script>")[0]
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    assert "script-src 'sha256-" + digest + "'" in page
    assert not re.search(r"(?:href|src)=['\"]https?://", page)
    with pytest.raises(ValueError, match="inspect_hangul"):
        nt.render_hangul_html({"schema": "nlptutti.score/1.0"})


@pytest.mark.parametrize("ref,hyp,options", [
    ([], [], {}), (["가"], [], {}), ("가", ["나"], {}), (["가"], "나", {}),
    ({"a": "가"}, {"b": "가"}, {}), ({"a": "가"}, ["나"], {}),
    (["가"], {"0": "나"}, {}), (["가"], [42], {}), (["가"], ["나"], {"ids": []}),
    ("가", "나", {"include_transcripts": "no"}), ("가", "나", {"rm_punctuation": 1}),
    ("가", "나", {"rate_mode": "x"}), ("가", "나", {"unicode_normalization": "x"}),
])
def test_reject_invalid_inputs(ref, hyp, options):
    with pytest.raises((ValueError, TypeError)):
        nt.inspect_hangul(ref, hyp, **options)


@pytest.mark.parametrize("ref,hyp", [("가" * 10001, ""), ("", "나" * 10001), ("가" * 1500, "나" * 1500)])
def test_reject_oversized_utterance_before_alignment(ref, hyp):
    with patch.object(hangul, "align_sequences") as align:
        with pytest.raises(ValueError, match="발화 1"):
            nt.inspect_hangul(ref, hyp)
        align.assert_not_called()


def test_cli_demo_and_privacy(tmp_path, capsys):
    assert main(["inspect", "--demo"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["summary"]["utterances"] == 12
    assert report["summary"]["hangul_substitutions"] == 8
    assert report["summary"]["changed_positions"] == {"initial": 2, "medial": 2, "final": 5}
    assert report["confusions"][0] == {
        "position": "final", "reference": "ㅁ", "hypothesis": "ㅂ", "count": 3, "aligned_reference_count": 5,
    }
    assert report["items"][0]["id"] == "U01"
    out = tmp_path / "결과 파일" / "분석.html"
    assert main(["inspect", "--demo", "--output", str(out)]) == 0
    assert embedded(out.read_text(encoding="utf-8")) == report


def test_published_examples_match_the_package(tmp_path, monkeypatch, capsys):
    root = Path(__file__).resolve().parents[1]
    monkeypatch.chdir(tmp_path)
    doc = (root / "docs/hangul.md").read_text(encoding="utf-8")
    snippet = doc.split("```python", 1)[1].split("```", 1)[0]
    exec(compile(snippet, "docs/hangul.md", "exec"), {})
    output = capsys.readouterr().out.splitlines()
    assert output[0] == "3" and "# " + output[1] in doc
    report = embedded(Path("report.html").read_text(encoding="utf-8"))
    assert report["summary"]["hangul_substitutions"] == 3
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert "nlptutti inspect --demo --output demo.html" in readme
    assert (root / "pic/hangul-report.png").read_bytes().startswith(b"\x89PNG")


@pytest.mark.parametrize("suffix,ref,hyp", [
    ("txt", "밤\r\n\r\n", "밥\n\n"),
    ("csv", "id,text\nprivate-a,밤\nprivate-b,\n", "id,text\nprivate-b,\nprivate-a,밥\n"),
    ("jsonl", '{"id":"private-a","text":"밤"}\n{"id":"private-b","text":""}',
     '{"id":"private-b","text":""}\n{"id":"private-a","text":"밥"}'),
])
def test_cli_files(tmp_path, suffix, ref, hyp):
    paths = [tmp_path / (name + "." + suffix) for name in ("정답", "가설")]
    for path, data in zip(paths, (ref, hyp)):
        path.write_bytes(data.encode("utf-8-sig"))
    args = ["inspect", *map(str, paths), "--unicode-normalization", "NFC", "--rate-mode", "standard", "--keep-punctuation"]
    out = tmp_path / "분석.json"
    assert main([*args, "--output", str(out)]) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report == nt.inspect_hangul(["밤", ""], ["밥", ""], rate_mode="standard",
                                      unicode_normalization="NFC", rm_punctuation=False)
    page = tmp_path / "분석.html"
    assert main([*args, "--include-transcripts", "--output", str(page)]) == 0
    rows = embedded(page.read_text(encoding="utf-8"))["items"]
    assert rows[0]["id"] == ("1" if suffix == "txt" else "private-a")
    assert rows[0]["reference"] == "밤" and rows[0]["hypothesis"] == "밥"


def test_cli_rejects_ambiguous_inputs_and_preserves_files(tmp_path):
    ref = tmp_path / "ref.txt"
    hyp = tmp_path / "hyp.txt"
    out = tmp_path / "report.html"
    ref.write_bytes(b"old")
    hyp.write_bytes(b"new")
    out.write_bytes(b"preserved")
    paths = [str(ref), str(hyp)]
    for args in ([], [str(ref)], ["--demo", *paths], ["--demo", "--input-format", "text"],
                 [*paths, "--include", "--output", str(out)],
                 [*paths, "--output", str(ref)], [*paths, "--output", str(out.with_suffix(".md"))]):
        with pytest.raises(SystemExit) as caught:
            main(["inspect", *args])
        assert caught.value.code == 2
    assert ref.read_bytes() == b"old"
    assert out.read_bytes() == b"preserved"
    for a, b in ((b"x\nx", b"x"), (b"a" * 1500, b"b" * 1500), (b"\xff", b"x")):
        ref.write_bytes(a)
        hyp.write_bytes(b)
        with pytest.raises(SystemExit) as caught:
            main(["inspect", *paths, "--output", str(out)])
        assert caught.value.code == 2
        assert out.read_bytes() == b"preserved"
