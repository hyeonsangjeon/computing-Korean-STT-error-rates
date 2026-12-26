import json
import os
import shutil
import subprocess
import tempfile
import unicodedata
from importlib import metadata
from pathlib import Path

import nlptutti as metrics


COMPARISON_INPUT = {
    "references": ["오늘 날씨가 맑습니다", "서울은 따뜻합니다"],
    "systems": {
        "baseline": ["오늘 날씨는 맑습니다", "서울은 춥습니다"],
        "candidate": ["오늘 날씨가 맑습니다", "서울은 따뜻합니다"],
    },
}


def _verify_imported_from_installation():
    workspace = os.environ.get("GITHUB_WORKSPACE")
    if not workspace:
        return
    try:
        Path(metrics.__file__).resolve().relative_to(Path(workspace).resolve())
    except ValueError:
        return
    raise AssertionError(
        f"nlptutti was imported from the source tree: {metrics.__file__}"
    )


def _verify_readme_fixture():
    workspace = os.environ.get("GITHUB_WORKSPACE")
    if not workspace:
        return
    fixture = Path(workspace) / "examples" / "comparison_input.json"
    assert json.loads(fixture.read_text(encoding="utf-8")) == COMPARISON_INPUT


def _verify_compare_api():
    report = metrics.compare_systems(
        COMPARISON_INPUT["references"],
        COMPARISON_INPUT["systems"],
        rate_mode="standard",
    )
    baseline, candidate = report["systems"]
    assert round(baseline["metrics"]["cer"]["micro"], 4) == 0.2353
    assert baseline["metrics"]["wer"]["micro"] == 0.4
    assert baseline["metrics"]["crr"]["micro"] == 0.76
    assert candidate["metrics"]["cer"]["micro"] == 0.0
    assert candidate["metrics"]["wer"]["micro"] == 0.0
    assert candidate["metrics"]["crr"]["micro"] == 1.0


def _verify_console_script():
    executable = shutil.which("nlptutti")
    assert executable is not None, "wheel did not install the nlptutti console script"
    help_result = subprocess.run(
        [executable, "--help"],
        check=True,
        capture_output=True,
        text=True,
    )
    assert "compare" in help_result.stdout

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        ref, hyp = root / "기준.txt", root / "전사.txt"
        ref.write_text("3.5만 원\n부산 바다\n", encoding="utf-8")
        hyp.write_text("35만 원\n부산바다\n", encoding="utf-8")
        score = json.loads(subprocess.check_output(
            [executable, "score", str(ref), str(hyp), "--format", "json"], encoding="utf-8"
        ))
        assert score["corpus"]["cer"]["deletions"] == 1
        assert score["corpus"]["crr"]["micro"] == 0.89
        html_path = root / "한글 리포트.html"
        subprocess.run([executable, "inspect", "--demo", "--output", str(html_path)], check=True)
        page = html_path.read_text(encoding="utf-8")
        assert "nlptutti.hangul/1.0" in page and "오늘 밤 기차로 출발합니다" in page
        assert "{{REPORT_JSON}}" not in page and "{{SCRIPT_HASH}}" not in page
        inspected = json.loads(subprocess.check_output(
            [executable, "inspect", str(ref), str(hyp)], encoding="utf-8"
        ))
        assert inspected["metrics"]["cer"] == score["corpus"]["cer"]
        assert "reference" not in inspected["items"][0]
        assert metrics.inspect_hangul("밤", "밥")["summary"]["changed_positions"]["final"] == 1
        input_path = root / "비교 입력.json"
        output_dir = root / "비교 결과"
        subprocess.run([executable, "sample", "--output", str(input_path)], check=True)
        assert json.loads(input_path.read_text(encoding="utf-8")) == COMPARISON_INPUT
        input_path.write_text(
            json.dumps(COMPARISON_INPUT, ensure_ascii=False, indent=2).replace("\n", "\r\n") + "\r\n",
            encoding="utf-8",
        )
        output_dir.mkdir()
        (output_dir / "report.json").write_text("old", encoding="utf-8")
        (output_dir / "report.md").write_text("old", encoding="utf-8")
        subprocess.run(
            [
                executable,
                "compare",
                str(input_path),
                "--rate-mode",
                "standard",
                "--output-dir",
                str(output_dir),
            ],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        json_report = json.loads(
            (output_dir / "report.json").read_text(encoding="utf-8")
        )
        markdown_report = (output_dir / "report.md").read_text(encoding="utf-8")

    assert json_report["schema"] == metrics.COMPARISON_SCHEMA
    assert json_report["systems"][1]["metrics"]["cer"]["micro"] == 0.0
    assert "| candidate | 0.000000 |" in markdown_report


def _verify_hardening():
    nfd = unicodedata.normalize("NFD", "서울")
    report = metrics.compare_systems(
        ["서울"], {"private-a": [nfd], "private-b": ["서울"]},
        keywords=["서울"], entities=["서울"],
        unicode_normalization="NFC", privacy_mode="aggregate",
    )
    assert report["systems"][0]["keywords"]["summary"]["recall"] == 1
    assert report["systems"][0]["id"] == "system-1"
    assert "서울" not in metrics.render_comparison_json(report)
    assert "private-a" not in metrics.render_comparison_markdown(report)
    result = metrics.evaluate_entities(
        ["서울대학교"], ["서울대학교"], ["서울"], unicode_normalization="NFD"
    )
    assert result["summary"]["reference_count"] == 0
    try:
        metrics.parse_transcript('{"text":"first","text":"second"}', "json")
    except metrics.TranscriptFormatError:
        pass
    else:
        raise AssertionError("installed parser accepted duplicate JSON keys")
    package_metadata = metadata.metadata("nlptutti")
    assert (package_metadata.get("License-Expression") or package_metadata.get("License")) == "MIT"


def main():
    _verify_imported_from_installation()
    _verify_readme_fixture()

    package_path = Path(metrics.__file__).resolve().parent
    assert (package_path / "py.typed").is_file()

    reference = "오늘 날씨가 맑습니다"
    hypothesis = "오늘 날씨는 맑습니다"
    cer = metrics.get_cer(reference, hypothesis, rate_mode="standard")
    wer = metrics.get_wer(reference, hypothesis, rate_mode="standard")
    crr = metrics.get_crr(reference, hypothesis, rate_mode="standard")

    assert set(cer) == {"cer", "substitutions", "deletions", "insertions"}
    assert set(wer) == {"wer", "substitutions", "deletions", "insertions"}
    assert set(crr) == {"crr", "substitutions", "deletions", "insertions"}
    assert round(cer["cer"], 4) == 0.1111
    assert round(wer["wer"], 4) == 0.3333
    assert crr["crr"] == 0.89
    assert cer["substitutions"] == 1
    assert wer["substitutions"] == 1
    assert crr["substitutions"] == 1

    transcript = metrics.parse_transcript(
        {"text": hypothesis, "language": "ko"},
        "json",
    )
    report = metrics.evaluate_transcript(
        reference,
        transcript,
        rate_mode="standard",
    )

    assert round(report["metrics"]["cer"]["value"], 4) == 0.1111
    assert round(report["metrics"]["wer"]["value"], 4) == 0.3333
    assert report["evaluator"]["version"] == metadata.version("nlptutti")
    assert report["provenance"]["source"]["format"] == "json"
    _verify_compare_api()
    _verify_console_script()
    _verify_hardening()
    print(f"verified installed nlptutti {report['evaluator']['version']}")


if __name__ == "__main__":
    main()
