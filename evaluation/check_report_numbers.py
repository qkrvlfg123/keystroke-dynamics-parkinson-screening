"""README 에 적힌 숫자가 저장된 결과 파일과 맞는지 대조.

실행:  python evaluation/check_report_numbers.py      (학습 데이터·네트워크 불필요)

`evaluation/report_stats.py` 와 `evaluation/nested_cv_shap.py` 는 원본 타이핑 데이터가
있어야 돌아갑니다(저장소에는 넣지 않습니다). 그래서 데이터 없이도 확인할 수 있는 것만
여기서 봅니다. 저장된 결과 JSON 과 README 의 숫자가 어긋났는지, 결과 JSON 끼리
앞뒤가 맞는지.

검사 묶음
1. 내부 재계산   참여자 수 합, 데이터셋별 합, 구간별 민감도·특이도, 신뢰구간이 점추정을 감싸는지,
                 순열검정 p 가 도달 가능한 최소값 이상인지
2. 파일 간 교차   report_stats.json 의 수정 전·후 값이 nested_cv_shap.json·점수 임계값 파일과 같은지
3. 문서 대조     README 본문과 표 6개(핵심 수치, 누적 AUC, K-Fold, 모델 비교, 집단 비교, 부록 D)의 숫자

종료 코드 0 이면 전부 일치, 1 이면 어긋난 항목을 출력합니다.
"""
from pathlib import Path
import json
import math
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"

bad = []
checks = 0

# 부트스트랩 신뢰구간은 두 스크립트가 각자 난수를 뽑아 계산하므로 몬테카를로 오차가 남습니다.
# (report_stats.py 는 생성기 하나를 여러 지표에 이어 씁니다.) 같은 지표의 파일 간 비교는
# 이 폭 안에서만 같다고 봅니다. 관측된 최대 차이는 0.004(수정 전 상한 0.933 대 0.937).
CI_TOL = 0.01


def ok(cond, msg):
    global checks
    checks += 1
    if not cond:
        bad.append(msg)


def num(text):
    """'0.874' '**0.874**' '66.6' 같은 표기에서 값을 꺼냅니다. 지수 표기(1e-06)도 그대로 읽습니다."""
    s = str(text)
    try:
        return float(s)
    except ValueError:
        return float(re.sub(r"[^0-9.\-]", "", s.replace(",", "")))


def near(a, b, tol):
    return abs(num(a) - num(b)) <= tol


def load(rel):
    with open(ROOT / rel, encoding="utf-8") as fh:
        return json.load(fh)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    readme = README.read_text(encoding="utf-8")

    stats = load("results/report_stats.json")
    nested = load("results/nested_cv_shap.json")
    nested_before = load("results/before_fix/nested_cv_shap.json")
    thr = load("ml_score_thresholds.json")
    thr_before = load("results/before_fix/ml_score_thresholds.json")

    dc = stats["data_check"]
    after, before = stats["fix_before_after"]["after"], stats["fix_before_after"]["before"]
    sc = stats["scoring"]

    # ── 1. 내부 재계산 ───────────────────────────────────────────────
    ok(dc["n_pd"] + dc["n_control"] == dc["n_rows"],
       f"참여자 수: 파킨슨 {dc['n_pd']} + 대조 {dc['n_control']} != 전체 {dc['n_rows']}")
    ok(sum(v["n"] for v in dc["by_dataset"].values()) == dc["n_rows"],
       "데이터셋별 참여자 수 합이 전체와 다릅니다")
    ok(sum(v["n_pd"] for v in dc["by_dataset"].values()) == dc["n_pd"],
       "데이터셋별 파킨슨 수 합이 전체와 다릅니다")
    ok(dc["duplicate_pID"] == 0, f"중복 참여자 ID {dc['duplicate_pID']}건")
    ok(nested["n_participants"] == dc["n_rows"] and nested["n_pd"] == dc["n_pd"],
       "nested_cv_shap.json 의 참여자 수가 report_stats.json 과 다릅니다")

    for label, side in (("수정 후", after), ("수정 전", before)):
        bands = side["bands"]
        n_ctrl = sum(b["control"] for b in bands.values())
        n_pd = sum(b["pd"] for b in bands.values())
        ok(n_ctrl == dc["n_control"] and n_pd == dc["n_pd"],
           f"{label} 구간별 인원 합({n_ctrl}·{n_pd})이 전체({dc['n_control']}·{dc['n_pd']})와 다릅니다")
        ok(num(side["upper"]) > num(side["lower"]),
           f"{label} 컷오프 순서가 뒤집혔습니다: 상 {side['upper']} 하 {side['lower']}")
        lo, hi = side["ci95"]
        ok(num(lo) <= num(side["loocv_auc"]) <= num(hi),
           f"{label} 신뢰구간 {lo}~{hi} 이 점추정 {side['loocv_auc']} 을 감싸지 않습니다")

    # 구간 기반 민감도·특이도 재계산: 안정 구간 밖의 파킨슨 비율, 상담 권장 밖의 대조 비율
    bands = after["bands"]
    sens = (bands["관찰 필요"]["pd"] + bands["상담 권장"]["pd"]) / dc["n_pd"]
    spec = (bands["안정"]["control"] + bands["관찰 필요"]["control"]) / dc["n_control"]
    ok(near(sc["sensitivity_outside_stable"], sens, 0.002),
       f"안정 구간 밖 민감도: 저장값 {sc['sensitivity_outside_stable']} != 재계산 {sens:.3f}")
    ok(near(sc["specificity_outside_refer"], spec, 0.002),
       f"상담 권장 밖 특이도: 저장값 {sc['specificity_outside_refer']} != 재계산 {spec:.3f}")
    # Youden J 는 구간이 아니라 단일 최적 임계값에서 계산된 값이라 위 두 값과 더해지지 않습니다.
    # 범위와 임계값 위치만 확인합니다.
    ok(0.0 <= num(sc["youden_J"]) <= 1.0, f"Youden J 가 0~1 범위를 벗어납니다: {sc['youden_J']}")
    ok(0.0 <= num(sc["youden_score"]) <= 100.0,
       f"Youden 최적 점수가 0~100 범위를 벗어납니다: {sc['youden_score']}")

    for name, m in stats["model_comparison_loocv"].items():
        lo, hi = m["ci95"]
        ok(num(lo) <= num(m["loocv_auc"]) <= num(hi),
           f"{name}: 신뢰구간 {lo}~{hi} 이 점추정 {m['loocv_auc']} 을 감싸지 않습니다")

    for label, src in (("수정 후", nested), ("수정 전", nested_before)):
        f = src["F_permutation_selection_inside_cv"]
        floor = 1 / (f["n_permutations"] + 1)
        ok(num(f["p_value"]) >= floor - 1e-9,
           f"{label} 순열검정 p {f['p_value']} 가 도달 가능한 최소값 {floor:.4f} 보다 작습니다")
        ok(num(f["observed_auc"]) > num(f["null_p95"]),
           f"{label} 관측 AUC {f['observed_auc']} 가 귀무분포 95 분위 {f['null_p95']} 이하인데 p 가 작습니다")

    # ── 2. 파일 간 교차 ─────────────────────────────────────────────
    ok(near(sc["loocv_auc"], nested["A_fixed3_lr_loocv"]["auc"], 0.0005),
       "LOOCV AUC: report_stats.json 과 nested_cv_shap.json 이 다릅니다")
    ok(near(after["loocv_auc"], nested["A_fixed3_lr_loocv"]["auc"], 0.0005),
       "수정 후 LOOCV AUC: 두 파일이 다릅니다")
    ok(near(before["loocv_auc"], nested_before["A_fixed3_lr_loocv"]["auc"], 0.0005),
       "수정 전 LOOCV AUC: 두 파일이 다릅니다")
    for i, side in enumerate(("low", "high")):
        ok(near(after["ci95"][i], nested["A_fixed3_lr_loocv"]["bootstrap_95ci"][i], CI_TOL),
           f"수정 후 신뢰구간 {side}: 두 파일 차이가 {CI_TOL} 를 넘습니다")
        ok(near(before["ci95"][i], nested_before["A_fixed3_lr_loocv"]["bootstrap_95ci"][i], CI_TOL),
           f"수정 전 신뢰구간 {side}: 두 파일 차이가 {CI_TOL} 를 넘습니다")
    ok(near(thr["upper"], sc["upper"], 0.05) and near(thr["lower"], sc["lower"], 0.05),
       "점수 컷오프: ml_score_thresholds.json 과 report_stats.json 이 다릅니다")
    ok(near(thr_before["upper"], before["upper"], 0.05)
       and near(thr_before["lower"], before["lower"], 0.05),
       "수정 전 점수 컷오프: 두 파일이 다릅니다")
    ok(near(sc["at_0.5"]["accuracy"], after["accuracy"], 0.0005)
       and near(sc["at_0.5"]["sensitivity"], after["sensitivity"], 0.0005)
       and near(sc["at_0.5"]["specificity"], after["specificity"], 0.0005),
       "임계값 0.5 지표: scoring 과 fix_before_after.after 가 다릅니다")

    # ── 3. 문서 대조 ────────────────────────────────────────────────
    # 숫자가 "어딘가에 있는지" 가 아니라, 그 문장이 걸리는 모든 자리에서 같은지를 봅니다.
    def every(pattern, wants, tol, label):
        hits = re.findall(pattern, readme)
        ok(bool(hits), f"README 에서 {label} 문장을 찾지 못했습니다")
        for hit in hits:
            got = hit if isinstance(hit, tuple) else (hit,)
            for g, w in zip(got, wants):
                if w is None:          # 저장소에 근거 파일이 없는 열(발표 당시 기록)은 건너뜁니다
                    continue
                ok(near(g, w, tol), f"README {label}: {g} != 결과 {w}")

    n_all, n_ctrl, n_pd = dc["n_rows"], dc["n_control"], dc["n_pd"]
    nd = nested["D_nested_feature_and_model_selection"]
    nd_b = nested_before["D_nested_feature_and_model_selection"]
    e, e_b = nested["E_cross_dataset_fixed3_lr"], nested_before["E_cross_dataset_fixed3_lr"]

    every(r"데이터 (\d+)명", [n_all], 0.001, "참여자 수(본문)")
    every(r"\((\d+)명: 대조군 (\d+)명, 파킨슨 (\d+)명", [n_all, n_ctrl, n_pd], 0.001, "참여자 구성")
    every(r"\| 참여자 \| (\d+)명 \(대조군 (\d+)명, 파킨슨 (\d+)명\)", [n_all, n_ctrl, n_pd], 0.001,
          "참여자 구성(데이터 표)")
    every(r"LOOCV AUC ([\d.]+) \(95% CI ([\d.]+)[–-]([\d.]+)\)",
          [after["loocv_auc"], nested["A_fixed3_lr_loocv"]["bootstrap_95ci"][0],
           nested["A_fixed3_lr_loocv"]["bootstrap_95ci"][1]], 0.0015, "핵심 결과의 AUC")
    every(r"\| LOOCV AUC[^|]*\| ([\d.]+) \(([\d.]+)[–\\~-]+([\d.]+)\) \| \*{0,2}([\d.]+)\*{0,2} "
          r"\(([\d.]+)[–\\~-]+([\d.]+)\) \|",
          [before["loocv_auc"], nested_before["A_fixed3_lr_loocv"]["bootstrap_95ci"][0],
           nested_before["A_fixed3_lr_loocv"]["bootstrap_95ci"][1],
           after["loocv_auc"], nested["A_fixed3_lr_loocv"]["bootstrap_95ci"][0],
           nested["A_fixed3_lr_loocv"]["bootstrap_95ci"][1]], 0.0015, "핵심 수치 표의 AUC")
    every(r"\| 정확도 / 민감도 / 특이도[^|]*\| ([\d.]+) / ([\d.]+) / ([\d.]+) \| "
          r"([\d.]+) / ([\d.]+) / ([\d.]+) \|",
          [before["accuracy"], before["sensitivity"], before["specificity"],
           after["accuracy"], after["sensitivity"], after["specificity"]], 0.0015,
          "임계값 0.5 지표")
    # 셀 전체가 굵게(**0.849 ± 0.105**) 적힌 줄도 걸려야 합니다. 역방향 시험 K04 에서
    # 굵은 줄을 건너뛰고 평범한 줄만 보고 있던 것이 드러나 패턴을 고쳤습니다.
    every(r"교차검증 안에 넣은 AUC \| \*{0,2}([\d.]+) ± ([\d.]+)\*{0,2} \| "
          r"\*{0,2}([\d.]+) ± ([\d.]+)\*{0,2} \|",
          [nd_b["outer_auc_mean"], nd_b["outer_auc_sd"], nd["outer_auc_mean"], nd["outer_auc_sd"]],
          0.0015, "선택까지 포함한 중첩 교차검증 AUC")
    every(r"\| D\. 피처 선택과 모델 선택 \|[^|]*\| ([\d.]+) ± ([\d.]+) \| ([\d.]+) ± ([\d.]+) \|",
          [nd_b["outer_auc_mean"], nd_b["outer_auc_sd"], nd["outer_auc_mean"], nd["outer_auc_sd"]],
          0.0015, "중첩 교차검증 표(부록 D)")
    every(r"\| 라벨 순열검정 \| p = ([\d.]+) \| p = ([\d.]+) \|",
          [nested_before["F_permutation_selection_inside_cv"]["p_value"],
           nested["F_permutation_selection_inside_cv"]["p_value"]], 0.0006, "순열검정 p")
    every(r"데이터셋 간 검증[^|]*\| ([\d.]+) / ([\d.]+) \| ([\d.]+) / ([\d.]+) \|",
          [e_b["MIT-CS2PD->MIT-CS1PD"]["auc"], e_b["MIT-CS1PD->MIT-CS2PD"]["auc"],
           e["MIT-CS2PD->MIT-CS1PD"]["auc"], e["MIT-CS1PD->MIT-CS2PD"]["auc"]], 0.0015,
          "데이터셋 간 검증 AUC")
    every(r"점수 컷오프[^|]*\| ([\d.]+) / ([\d.]+) \| ([\d.]+) / ([\d.]+) \|",
          [thr_before["upper"], thr_before["lower"], thr["upper"], thr["lower"]], 0.05,
          "점수 컷오프")

    # 누적 AUC 표의 '변경 후' 열
    inc = stats["incremental_loocv_auc"]
    inc_rows = re.findall(r"^\| [123] \| `[^|]+` \| ([\d.]+) \| ([\d.]+) \|", readme, re.M)
    ok(len(inc_rows) == 3, f"README 누적 AUC 표에서 3줄을 찾지 못했습니다 ({len(inc_rows)}줄)")
    for (_, after_col), key in zip(inc_rows, ["hold_std", "hold_std + left_cv",
                                              "hold_std + left_cv + hold_p90"]):
        ok(near(after_col, inc[key], 0.0015),
           f"누적 AUC 표 '{key}': README {after_col} != 결과 {inc[key]}")

    # K-Fold 표의 '변경 전·후' 열
    kf = stats["kfold_auc"]
    for label, key in (("5-Fold", "5-fold x20"), ("10-Fold", "10-fold x20")):
        every(rf"\| {label} \| [\d.]+ \| ([\d.]+) ± ([\d.]+) \(20회 반복\) \| "
              rf"([\d.]+) ± ([\d.]+) \(20회 반복\) \|",
              [None, None, kf[key]["mean"], kf[key]["sd"]], 0.0015, f"{label} 교차검증(변경 후)")

    # 6.2 Out-of-fold SHAP 표. 18개 값이 G_shap 에 그대로 있는데 README 와 대조하지
    # 않아, README 쪽이 틀어져도 아무 검사가 잡지 못했습니다. 2026-12-06 에 넣었습니다.
    gs = nested["G_shap"]
    for feat in ("left_cv", "hold_p90", "hold_std"):
        lg, rf = gs["logistic_oof"][feat], gs["random_forest_oof"][feat]
        every(rf"\| `{feat}` \| ([\d.]+) \| ([\d.]+) \| ([\d.]+) \| ([\d.]+) \| "
              rf"([\d.]+) / ([\d.]+) \|",
              [lg["mean_abs_shap"], lg["median_abs_shap"],
               rf["mean_abs_shap"], rf["median_abs_shap"], None, None],
              0.0006, f"Out-of-fold SHAP 표({feat})")
        # 순위상관 두 열은 README 가 소수 둘째 자리까지만 적어 허용오차를 따로 둡니다
        every(rf"\| `{feat}` \| [\d.]+ \| [\d.]+ \| [\d.]+ \| [\d.]+ \| "
              rf"([\d.]+) / ([\d.]+) \|",
              [lg["direction_spearman"], rf["direction_spearman"]],
              0.006, f"Out-of-fold SHAP 순위상관({feat})")

    # 모델 비교 표(수정 후 열)
    comp = stats["model_comparison_loocv"]
    alias = {"로지스틱 회귀": "로지스틱 회귀", "가우시안 나이브베이즈": "가우시안 NB",
             "RBF-SVM": "RBF-SVM", "KNN (k=5)": "KNN (k=5)", "랜덤포레스트": "랜덤포레스트",
             "그래디언트 부스팅": "그래디언트 부스팅"}
    comp_rows = re.findall(r"^\| \*{0,2}([가-힣A-Za-z0-9\- ()=]+?)\*{0,2} \| "
                           r"\*{0,2}([\d.]+)\*{0,2} \(([\d.]+)[–-]([\d.]+)\) \| [^|]*\|$",
                           readme, re.M)
    matched = 0
    for name, auc, lo, hi in comp_rows:
        key = alias.get(name.strip())
        if key is None or key not in comp:
            continue
        m = comp[key]
        ok(near(auc, m["loocv_auc"], 0.0015), f"모델 비교 {name}: AUC {auc} != {m['loocv_auc']}")
        ok(near(lo, m["ci95"][0], 0.0015) and near(hi, m["ci95"][1], 0.0015),
           f"모델 비교 {name}: 신뢰구간 {lo}~{hi} != {m['ci95']}")
        matched += 1
    ok(matched == len(comp), f"README 모델 비교 표에서 {len(comp)}개 모델을 찾지 못했습니다 ({matched}개)")

    # 집단 비교 표
    grp = stats["features"]["group_comparison"]
    # 지수는 유니코드 상단 숫자(10⁻⁷)로 적혀 있어 ASCII 숫자로는 걸리지 않습니다.
    SUP = {"⁰": 0, "¹": 1, "²": 2, "³": 3, "⁴": 4, "⁵": 5, "⁶": 6, "⁷": 7, "⁸": 8, "⁹": 9}
    rows = re.findall(r"^\| `(hold_std|left_cv|hold_p90)` \| ([\d.]+)초? \| ([\d.]+)초? \| "
                      r"([\d.]+) × 10⁻([⁰¹²³⁴⁵⁶⁷⁸⁹]) \| ([\d.]+) \| ([\d.]+) \| ([\d.]+) \|",
                      readme, re.M)
    ok(len(rows) == 3, f"README 집단 비교 표에서 3줄을 찾지 못했습니다 ({len(rows)}줄)")
    for key, med_c, med_pd, mant, expo, d_val, r_val, auc1 in rows:
        g = grp[key]
        ok(near(med_c, g["median_control"], 0.0006),
           f"집단 비교 {key}: 대조군 중앙값 {med_c} != {g['median_control']}")
        ok(near(med_pd, g["median_pd"], 0.0006),
           f"집단 비교 {key}: 파킨슨군 중앙값 {med_pd} != {g['median_pd']}")
        p_doc = float(mant) * 10 ** (-SUP[expo])
        ok(abs(math.log10(p_doc) - math.log10(g["mannwhitney_p"])) < 0.02,
           f"집단 비교 {key}: p {p_doc:.2e} != {g['mannwhitney_p']:.2e}")
        ok(near(d_val, g["cohens_d"], 0.006), f"집단 비교 {key}: Cohen's d {d_val} != {g['cohens_d']}")
        ok(near(r_val, g["pointbiserial_r"], 0.0015),
           f"집단 비교 {key}: 상관 {r_val} != {g['pointbiserial_r']}")
        ok(near(auc1, g["auc_single_feature"], 0.0015),
           f"집단 비교 {key}: 단독 AUC {auc1} != {g['auc_single_feature']}")

    if bad:
        print(f"어긋난 항목 {len(bad)}건 (검사 {checks}개)")
        for b in bad:
            print("  -", b)
        return 1
    print(f"검사 {checks}개 전부 일치 (내부 재계산, 파일 간 교차, README 본문·표 6개 대조)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
