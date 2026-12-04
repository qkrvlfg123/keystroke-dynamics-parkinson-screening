"""README 의 핵심 수치가 results/ 의 결과 파일에서 그대로 재현되는지 확인한다.

이 저장소의 README 는 오류 수정 전후 값을 나란히 싣는다. 두 열 모두 각각의 결과 파일
(results/ 과 results/before_fix/)과 대조해, 어느 한쪽만 고쳐 어긋나는 일을 막는다.
표준 라이브러리만 쓰므로 추가 설치 없이 실행할 수 있다.

    python tests/test_readme_numbers.py     # 단독 실행
    python -m pytest tests                  # pytest 가 있으면
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")


def _json(rel: str) -> dict:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


STATS = _json("results/report_stats.json")
NESTED = _json("results/nested_cv_shap.json")
NESTED_BEFORE = _json("results/before_fix/nested_cv_shap.json")
CUTOFF = _json("ml_score_thresholds.json")
CUTOFF_BEFORE = _json("results/before_fix/ml_score_thresholds.json")


def _row(label: str) -> tuple[str, str]:
    """변경 전/후 표에서 한 줄을 찾아 (변경 전 칸, 변경 후 칸) 을 돌려준다."""
    m = re.search(r"^\| " + re.escape(label) + r" \| (.+?) \| (.+?) \|$", README, re.MULTILINE)
    assert m is not None, f"README 의 변경 전후 표에서 '{label}' 줄을 찾지 못했다"
    return m.group(1), m.group(2)


def _numbers(cell: str) -> list[float]:
    return [float(x) for x in re.findall(r"\d+\.\d+", cell)]


def test_data_scale_matches_results():
    """참여자 85명(대조군 43 · 파킨슨 42)이 데이터 점검 결과와 같아야 한다."""
    check = STATS["data_check"]
    assert check["n_rows"] == 85 and check["n_control"] == 43 and check["n_pd"] == 42, check
    assert NESTED["n_participants"] == 85 and NESTED["n_pd"] == 42
    assert "85명: 대조군 43명, 파킨슨 42명" in README
    mentions = set(re.findall(r"공개 (?:타이핑 )?데이터 (\d+)명", README))
    assert mentions == {"85"}, mentions


def test_readme_headline_auc_matches_results():
    """상단 핵심 결과 줄의 LOOCV AUC 와 신뢰구간이 결과 파일과 같아야 한다."""
    m = re.search(r"LOOCV AUC (\d\.\d{3}) \(95% CI (\d\.\d{3})[–-](\d\.\d{3})\)", README)
    assert m is not None, "README 상단에서 LOOCV AUC 표기를 찾지 못했다"
    auc, lo, hi = (float(x) for x in m.groups())
    src = NESTED["A_fixed3_lr_loocv"]
    assert round(src["auc"], 3) == auc, (src["auc"], auc)
    assert src["bootstrap_95ci"] == [lo, hi], (src["bootstrap_95ci"], (lo, hi))


def test_loocv_auc_row_matches_both_result_sets():
    """변경 전후 표의 LOOCV AUC 줄이 각각의 결과 파일과 같아야 한다."""
    before, after = _row("LOOCV AUC (3피처, 로지스틱)")
    b_auc, b_lo, b_hi = _numbers(before)
    a_auc, a_lo, a_hi = _numbers(after)
    src_b = NESTED_BEFORE["A_fixed3_lr_loocv"]
    src_a = NESTED["A_fixed3_lr_loocv"]
    assert round(src_b["auc"], 3) == b_auc, (src_b["auc"], b_auc)
    assert src_b["bootstrap_95ci"] == [b_lo, b_hi], (src_b["bootstrap_95ci"], (b_lo, b_hi))
    assert round(src_a["auc"], 3) == a_auc, (src_a["auc"], a_auc)
    assert src_a["bootstrap_95ci"] == [a_lo, a_hi], (src_a["bootstrap_95ci"], (a_lo, a_hi))


def test_threshold_metrics_row_matches_results():
    """정확도 · 민감도 · 특이도 줄(임계값 0.5)이 결과 파일과 같아야 한다."""
    before, after = _row("정확도 / 민감도 / 특이도 (임계값 0.5)")
    fix = STATS["fix_before_after"]
    for cell, src in ((before, fix["before"]), (after, fix["after"])):
        acc, sens, spec = _numbers(cell)
        assert round(src["accuracy"], 3) == acc, (src["accuracy"], acc)
        assert round(src["sensitivity"], 3) == sens, (src["sensitivity"], sens)
        assert round(src["specificity"], 3) == spec, (src["specificity"], spec)
    # 같은 지표가 점수화 절(scoring)과 수정 전후 절(fix_before_after)에 따로 적혀 있다.
    # 한쪽만 고치면 README 와는 맞으면서 저장소 안에서 어긋나므로 세 값을 모두 대조한다.
    scoring = STATS["scoring"]["at_0.5"]
    for key in ("accuracy", "sensitivity", "specificity"):
        where = f"점수화 결과와 수정 후 {key} 가 어긋난다"
        assert round(scoring[key], 3) == round(fix["after"][key], 3), (where, scoring[key], fix["after"][key])


def test_nested_cv_row_matches_results():
    """선택 과정을 교차검증 안에 넣은 AUC 줄(평균 ± 표준편차)이 결과 파일과 같아야 한다."""
    before, after = _row("피처 · 모델 선택까지 교차검증 안에 넣은 AUC")
    for cell, src in ((before, NESTED_BEFORE), (after, NESTED)):
        mean, sd = _numbers(cell)
        d = src["D_nested_feature_and_model_selection"]
        assert round(d["outer_auc_mean"], 3) == mean, (d["outer_auc_mean"], mean)
        assert round(d["outer_auc_sd"], 3) == sd, (d["outer_auc_sd"], sd)


def test_permutation_p_row_matches_results():
    """라벨 순열검정 p 가 두 결과 파일과 같고, README 의 모든 표기가 일치해야 한다."""
    p_after = NESTED["F_permutation_selection_inside_cv"]["p_value"]
    p_before = NESTED_BEFORE["F_permutation_selection_inside_cv"]["p_value"]
    assert round(p_after, 3) == round(p_before, 3) == 0.005, (p_before, p_after)
    mentions = set(re.findall(r"p = (\d\.\d+)", README))
    assert mentions == {"0.005"}, mentions


def test_cross_dataset_row_matches_results():
    """데이터셋 간 검증 줄(CS2→CS1 / CS1→CS2)이 결과 파일과 같아야 한다."""
    before, after = _row("데이터셋 간 검증 (CS2→CS1 / CS1→CS2)")
    for cell, src in ((before, NESTED_BEFORE), (after, NESTED)):
        v21, v12 = _numbers(cell)
        e = src["E_cross_dataset_fixed3_lr"]
        assert round(e["MIT-CS2PD->MIT-CS1PD"]["auc"], 3) == v21, (e["MIT-CS2PD->MIT-CS1PD"]["auc"], v21)
        assert round(e["MIT-CS1PD->MIT-CS2PD"]["auc"], 3) == v12, (e["MIT-CS1PD->MIT-CS2PD"]["auc"], v12)


def test_score_cutoff_row_matches_threshold_files():
    """점수 컷오프 줄(안정 / 상담 권장)이 임계값 파일과 같아야 한다."""
    before, after = _row("점수 컷오프 (안정 / 상담 권장)")
    for cell, src in ((before, CUTOFF_BEFORE), (after, CUTOFF)):
        upper, lower = _numbers(cell)
        assert src["upper"] == upper, (src["upper"], upper)
        assert src["lower"] == lower, (src["lower"], lower)
    assert CUTOFF["target"] == 0.85, CUTOFF["target"]
    assert "민감도 · 특이도 85% 기준" in README


def test_three_features_are_the_ones_in_results():
    """README 가 밝힌 최종 피처 3개가 결과 파일의 비교 대상과 같아야 한다."""
    features = set(STATS["features"]["group_comparison"])
    assert features == {"hold_std", "left_cv", "hold_p90"}, features
    for name in features:
        assert f"`{name}`" in README, name
    assert set(STATS["features"]["vif_among_3"]) == features


def test_incremental_auc_ends_at_headline_value():
    """피처를 하나씩 더할 때의 마지막 AUC 가 상단 핵심 결과의 값과 같아야 한다."""
    inc = STATS["incremental_loocv_auc"]
    assert round(inc["hold_std + left_cv + hold_p90"], 4) == round(NESTED["A_fixed3_lr_loocv"]["auc"], 4), inc
    assert inc["hold_std"] < inc["hold_std + left_cv"] < inc["hold_std + left_cv + hold_p90"], inc


def test_logistic_was_the_best_of_the_compared_models():
    """로지스틱 회귀 채택 서술이 모델 비교 결과와 맞아야 한다."""
    comp = STATS["model_comparison_loocv"]
    best = max(comp, key=lambda k: comp[k]["loocv_auc"])
    assert best == "로지스틱 회귀", (best, {k: v["loocv_auc"] for k, v in comp.items()})
    assert len(comp) == 6, f"README 는 모델 6개 비교라고 적었다 ({len(comp)}개)"
    assert "6개 모델 비교, 로지스틱 회귀 채택" in README


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"PASS  {name}")
        except AssertionError as e:
            failed += 1
            print(f"FAIL  {name}: {e}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    sys.exit(1 if failed else 0)
