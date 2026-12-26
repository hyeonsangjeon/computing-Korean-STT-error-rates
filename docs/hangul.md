# 한글 오류 분석

인식 결과에 `밤 → 밥`이 여러 번 나타났다면 다른 단어에서도 받침 `ㅁ`이 `ㅂ`으로 바뀌는지 확인해 보세요. `inspect`는 한글 음절을 초성·중성·받침으로 나눠 같은 변화가 생긴 발화를 모아 줍니다. 전사문에 적힌 글자를 비교하므로 음성이나 인식 모델이 필요 없습니다.

## 내장 예제로 시작하기

```bash
python -m pip install nlptutti==0.0.0.28
nlptutti inspect --demo --output demo.html
```

브라우저에서 `demo.html`을 엽니다. 파일 하나에 데이터와 화면이 모두 들어 있어 오프라인에서도 쓸 수 있습니다.

1. 전체 12개 발화에서 한글 음절 치환은 8건입니다. 초성 2건, 중성 2건, 받침 5건을 합하면 9건입니다. `꽃 → 곳`에서 초성과 받침이 함께 바뀌었기 때문입니다.
2. **받침 ㅁ → ㅂ**을 선택하면 세 발화가 남습니다. `3건 / 5쌍`은 양쪽 모두 완성형 한글인 쌍 중 기준 글자의 받침이 `ㅁ`인 경우가 다섯 번이고, 그중 세 번이 `ㅂ`으로 바뀌었다는 뜻입니다. 한 발화에서도 같은 변화가 여러 번 나올 수 있습니다.
3. 첫 행을 펼치면 `오늘 밤 기차로 출발합니다`에서 `밤`이 `밥`으로 바뀐 위치가 보입니다. 정렬은 CER에 쓰인 문자를 기준으로 합니다. 위쪽은 기준, 아래쪽은 인식 결과입니다.
4. **CER 0 · WER 차이**를 선택하면 `부산 바다 → 부산바다`가 보입니다. **문자 삭제**에서는 `3.5만 원 → 35만 원`에서 사라진 점을 확인할 수 있습니다. 필터를 바꿔도 상단 점수와 자모 통계는 전체 발화 기준입니다.

## 내 파일로 확인하기

```bash
nlptutti inspect ref.txt hyp.txt --output report.html
nlptutti inspect ref.csv hyp.csv --include-transcripts --output detail.html
nlptutti inspect ref.jsonl hyp.jsonl --unicode-normalization NFC --output analysis.json
```

입력은 [score와 같은 규칙](score.md)을 따릅니다. UTF-8 TXT는 한 줄에 한 발화씩 순서대로, CSV·JSONL은 `id`와 `text`를 읽고 ID 순으로 맞춥니다. 인식 결과가 비었어도 해당 줄이나 ID를 남겨 주세요. 확장자가 없으면 `--input-format text`, `csv`, `jsonl` 중 하나를 지정하세요.

- 출력 경로를 생략하면 JSON을 표준 출력으로 보냅니다. 파일은 `.html` 또는 `.json`으로 저장합니다. 잘못된 입력과 쓰기 오류의 종료 코드는 `2`입니다.
- 기본값은 `normalized`, Unicode 변환 없음, 숫자 사이의 점을 제외한 문장부호 제거입니다. 기존 평가와 같은 설정을 쓰려면 필요에 따라 `--rate-mode standard`, `--keep-punctuation`, `--unicode-normalization NFC` 등을 지정합니다.
- 기본 리포트에서 발화 번호는 TXT 줄 번호 또는 ID 정렬 후 순서이며 1부터 셉니다. 원문과 ID는 제외하지만 발화별 점수, 편집 위치와 자모 조각은 남습니다. 이 정보만으로도 일부 내용을 추측할 수 있습니다.
- `--include-transcripts`를 켜면 원문, 실제 채점한 문자열, 편집 문자와 ID가 파일에 저장됩니다. 검색이나 필터로 숨겨도 파일에는 그대로 남습니다. 공유 전에 내용을 확인하세요. `--demo`는 설치본의 합성 예문과 ID를 항상 포함합니다.

## Python에서 분석하기

```python
from pathlib import Path
import nlptutti as nt

result = nt.inspect_hangul(
    ["밤", "잠", "봄", "꽃"],
    ["밥", "잡", "봄", "곳"],
)
print(result["summary"]["hangul_substitutions"])  # 3
print(result["confusions"][0])
# {'position': 'final', 'reference': 'ㅁ', 'hypothesis': 'ㅂ', 'count': 2, 'aligned_reference_count': 3}
Path("report.html").write_text(nt.render_hangul_html(result), encoding="utf-8")
```

한 문장은 `nt.inspect_hangul("밤", "밥")`으로 확인할 수 있습니다. 여러 발화는 길이가 같은 두 목록이나 ID 집합이 같은 두 사전으로 전달합니다. 목록에 ID를 붙이려면 `ids=[...]`를 함께 넘기세요. 원문은 `include_transcripts=True`로 포함합니다. `render_hangul_html`에는 이 함수가 반환한 결과를 그대로 넘기세요. 전달한 보고서 전체를 HTML에 담습니다.

## JSON 읽기

`nlptutti.hangul/1.0`에는 평가기 버전(`evaluator`), 적용한 전처리와 분모(`options`), 전체 점수(`metrics`), 한글 집계(`summary`), 변화 목록(`confusions`), 발화별 결과(`items`)가 있습니다.

| 항목 | 집계 기준 |
| --- | --- |
| `metrics` | 기존 `evaluate_corpus`의 CER·WER·CRR과 같은 비율입니다. HTML은 전체 편집 횟수를 합산한 micro 값을 백분율로 표시합니다. |
| `aligned_hangul_pairs` | 일치와 치환 중 양쪽 모두 완성형 한글인 쌍의 수입니다. |
| `hangul_substitutions` | 이 쌍 중 글자가 달라진 횟수입니다. 나머지 치환은 `other_substitutions`에 들어갑니다. |
| `changed_positions` | 초성 `initial`, 중성 `medial`, 받침 `final`이 바뀐 횟수입니다. 각 막대의 전체 길이는 한글 치환 건수입니다. |
| `confusions` | 기준 자모에서 인식 자모로 바뀐 횟수와 해당 위치의 기준 자모 출현 횟수입니다. 빈 문자열은 받침 없음입니다. 빈도가 같으면 초성·중성·받침 순, 그다음 기준·인식 자모의 코드 포인트 순입니다. |
| `items[].edits` | 일치를 제외한 문자 편집입니다. 양쪽 `*_position`은 전처리된 문자열의 0부터 시작하는 코드 포인트 위치입니다. 삽입 때 기준 위치와 삭제 때 인식 위치는 글자 사이 경계입니다. |

## 해석 범위

문자 정렬은 [기존 경로와 동률 규칙](alignment-performance.md)을 따릅니다. `강 → 가`는 받침이 사라진 한글 치환입니다. `강` 한 글자가 통째로 사라지면 문자 삭제로만 셉니다. 숫자, 영문, 독립 자모 등은 한글 쌍 집계에서 빠져도 CER에는 반영됩니다.

[Unicode 16.0 §3.12](https://www.unicode.org/versions/Unicode16.0.0/core-spec/chapter-3/#G24646)의 현대 한글 음절 순서(U+AC00~U+D7A3)에 따라 위치를 구분합니다. 겹받침도 한 위치입니다. NFD·NFKD로 풀어진 자모는 완성형 음절 집계에서 빠집니다. 조합형이 섞였다면 양쪽에 NFC를 명시해 다시 확인하세요. 정규화에 따라 CER 자체도 달라질 수 있습니다.

이 집계는 표기 차이를 설명합니다. 발음이나 음향 모델의 오류 원인, 의미가 같은지는 판단하지 않습니다.

`inspect`는 문자 정렬 경로를 메모리에 만듭니다. 발화 하나를 전처리한 뒤 양쪽 중 하나라도 10,000자를 넘거나 `(기준 글자 수 + 1) × (인식 글자 수 + 1)`이 2,000,000을 넘으면 중단합니다. 긴 녹음은 기준과 인식 결과를 같은 발화 단위로 나눠 주세요.
