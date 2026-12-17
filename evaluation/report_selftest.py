"""`evaluation/check_report_numbers.py` 의 역방향 시험.

실행:  python evaluation/report_selftest.py      (학습 데이터·네트워크 불필요)

대조 도구가 "전부 일치"를 출력한다는 사실만으로는 그 도구가 무엇을 실제로 막고 있는지
알 수 없습니다. 이 스크립트는 저장소 파일을 임시 폴더로 복사해 한 곳씩 일부러 어긋나게
바꾸고, 대조 도구를 그대로 돌려 어긋남이 보고되는지 확인합니다.

보고되지 않는 변경은 대조가 덮지 못하는 범위이므로 근거와 함께 표에 남깁니다.
원본 파일은 바꾸지 않습니다. 각 사례는 임시 폴더에서만 적용됩니다.
"""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


# ── 바꾸는 방법 ──────────────────────────────────────────────────────

def patch(tmp, rel, old, new):
    path = Path(tmp) / rel
    src = path.read_text(encoding="utf-8")
    assert src.count(old) == 1, f"{rel}: 바꿀 대상이 1개가 아닙니다 ({src.count(old)}개)"
    path.write_text(src.replace(old, new), encoding="utf-8", newline="")


def edit_json(tmp, rel, fn):
    path = Path(tmp) / rel
    data = json.loads(path.read_text(encoding="utf-8"))
    fn(data)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8", newline="")


def m_readme_headline_auc(tmp):
    """README 핵심 결과의 AUC 를 0.874 에서 0.884 로 바꿉니다."""
    patch(tmp, "README.md", "LOOCV AUC 0.874 (95% CI 0.789–0.942)",
          "LOOCV AUC 0.884 (95% CI 0.789–0.942)")


def m_readme_before_ci(tmp):
    """핵심 수치 표의 수정 전 신뢰구간 상한을 0.933 에서 0.953 으로 바꿉니다."""
    patch(tmp, "README.md", "| 0.860 (0.766–0.933) | **0.874** (0.789–0.942) |",
          "| 0.860 (0.766–0.953) | **0.874** (0.789–0.942) |")


def m_readme_sensitivity(tmp):
    """핵심 수치 표의 수정 후 민감도를 0.762 에서 0.800 으로 바꿉니다(두 줄 중 한 줄만)."""
    # 같은 수치 줄이 README 에 두 군데 있습니다. 한 군데만 바꿔 "모든 자리에서 같은지" 를
    # 보는 대조 방식이 작동하는지 함께 확인합니다.
    patch(tmp, "README.md",
          "| 정확도 / 민감도 / 특이도 (임계값 0.5) | 0.800 / 0.762 / 0.837 | 0.812 / 0.762 / 0.860 |",
          "| 정확도 / 민감도 / 특이도 (임계값 0.5) | 0.800 / 0.762 / 0.837 | 0.812 / 0.800 / 0.860 |")


def m_readme_nested(tmp):
    """중첩 교차검증 AUC 의 표준편차를 0.105 에서 0.085 로 바꿉니다."""
    patch(tmp, "README.md", "**0.849 ± 0.105**", "**0.849 ± 0.085**")


def m_readme_permutation(tmp):
    """순열검정 p 를 0.005 에서 0.001 로 바꿉니다."""
    patch(tmp, "README.md", "| 라벨 순열검정 | p = 0.005 | p = 0.005 |",
          "| 라벨 순열검정 | p = 0.005 | p = 0.001 |")


def m_readme_cross_dataset(tmp):
    """데이터셋 간 검증 AUC 를 0.944 에서 0.900 으로 바꿉니다."""
    patch(tmp, "README.md", "| 0.936 / 0.842 | 0.944 / 0.856 |",
          "| 0.936 / 0.842 | 0.900 / 0.856 |")


def m_readme_cutoff(tmp):
    """점수 컷오프를 66.2 에서 70.0 으로 바꿉니다."""
    patch(tmp, "README.md",
          "| 점수 컷오프 (안정 / 상담 권장) | 66.6 / 49.9 | 66.2 / 52.2 |",
          "| 점수 컷오프 (안정 / 상담 권장) | 66.6 / 49.9 | 70.0 / 52.2 |")


def m_readme_group_p(tmp):
    """집단 비교 표의 p 지수를 10⁻⁷ 에서 10⁻⁹ 로 바꿉니다."""
    patch(tmp, "README.md", "| 7.6 × 10⁻⁷ |", "| 7.6 × 10⁻⁹ |")


def m_readme_kfold(tmp):
    """5-Fold 표의 변경 후 평균을 0.880 에서 0.900 으로 바꿉니다."""
    patch(tmp, "README.md", "| 0.880 ± 0.084 (20회 반복) |", "| 0.900 ± 0.084 (20회 반복) |")


def m_readme_model_table(tmp):
    """모델 비교 표의 KNN AUC 를 0.795 에서 0.820 으로 바꿉니다."""
    patch(tmp, "README.md", "| KNN (k=5) | 0.795 (0.694–0.888) | — |",
          "| KNN (k=5) | 0.820 (0.694–0.888) | — |")


def m_stats_group_counts(tmp):
    """참여자 구성(대조군 수)을 43 에서 44 로 바꿉니다."""
    def fix(d):
        d["data_check"]["n_control"] = 44
    edit_json(tmp, "results/report_stats.json", fix)


def m_stats_bands(tmp):
    """구간별 인원을 한 칸 옮깁니다(안정 구간의 파킨슨 1명을 상담 권장으로)."""
    def fix(d):
        b = d["fix_before_after"]["after"]["bands"]
        b["안정"]["pd"] -= 1
        b["상담 권장"]["pd"] += 1
    edit_json(tmp, "results/report_stats.json", fix)


def m_stats_model_ci(tmp):
    """모델 비교의 신뢰구간을 점추정 밖으로 옮깁니다."""
    def fix(d):
        d["model_comparison_loocv"]["RBF-SVM"]["ci95"] = [0.85, 0.95]
    edit_json(tmp, "results/report_stats.json", fix)


def m_nested_auc(tmp):
    """nested_cv_shap.json 의 LOOCV AUC 를 바꿔 report_stats.json 과 어긋나게 합니다."""
    def fix(d):
        d["A_fixed3_lr_loocv"]["auc"] = 0.9
    edit_json(tmp, "results/nested_cv_shap.json", fix)


def m_permutation_floor(tmp):
    """순열검정 p 를 순열 횟수로 도달할 수 없는 값으로 바꿉니다."""
    def fix(d):
        d["F_permutation_selection_inside_cv"]["p_value"] = 0.0001
    edit_json(tmp, "results/nested_cv_shap.json", fix)


def m_threshold_file(tmp):
    """점수 임계값 파일의 상단 컷오프를 바꿔 report_stats.json 과 어긋나게 합니다."""
    def fix(d):
        d["upper"] = 70.0
    edit_json(tmp, "ml_score_thresholds.json", fix)


def m_presentation_column(tmp):
    """발표 당시 기록 열의 값을 바꿉니다(근거 파일이 없는 열)."""
    patch(tmp, "README.md", "| 5-Fold | 0.852 |", "| 5-Fold | 0.800 |")


def m_c_sensitivity(tmp):
    """정규화 세기(C)별 AUC 를 바꿉니다."""
    def fix(d):
        d["c_sensitivity_loocv_auc"]["10.0"] = 0.95
    edit_json(tmp, "results/report_stats.json", fix)


# (ID, 바꾼 내용, 적용 함수, 기대)
CASES = [
    ("K01", "README 핵심 결과의 AUC", m_readme_headline_auc, "잡힘"),
    ("K02", "README 수정 전 신뢰구간 상한", m_readme_before_ci, "잡힘"),
    ("K03", "README 수정 후 민감도", m_readme_sensitivity, "잡힘"),
    ("K04", "README 중첩 교차검증 표준편차", m_readme_nested, "잡힘"),
    ("K05", "README 순열검정 p", m_readme_permutation, "잡힘"),
    ("K06", "README 데이터셋 간 검증 AUC", m_readme_cross_dataset, "잡힘"),
    ("K07", "README 점수 컷오프", m_readme_cutoff, "잡힘"),
    ("K08", "README 집단 비교 표의 p 지수", m_readme_group_p, "잡힘"),
    ("K09", "README K-Fold 표의 평균", m_readme_kfold, "잡힘"),
    ("K10", "README 모델 비교 표의 AUC", m_readme_model_table, "잡힘"),
    ("K11", "결과 JSON 의 대조군 인원", m_stats_group_counts, "잡힘"),
    ("K12", "결과 JSON 의 구간별 인원", m_stats_bands, "잡힘"),
    ("K13", "모델 비교 신뢰구간을 점추정 밖으로", m_stats_model_ci, "잡힘"),
    ("K14", "두 파일의 LOOCV AUC 를 어긋나게", m_nested_auc, "잡힘"),
    ("K15", "순열검정 p 를 도달 불가 값으로", m_permutation_floor, "잡힘"),
    ("K16", "점수 임계값 파일의 컷오프", m_threshold_file, "잡힘"),
    ("K17", "발표 당시 기록 열의 값", m_presentation_column, "덮이지 않음"),
    ("K18", "정규화 세기별 AUC", m_c_sensitivity, "덮이지 않음"),
]

# 기대를 "덮이지 않음" 으로 둔 두 사례의 근거.
#
# K17 (발표 당시 기록 열) - 대조할 상대가 없습니다.
#   README 의 "발표 당시" 열은 2026-11 발표 자료에 남은 기록입니다. 당시 설정과 코드가
#   남아 있지 않아 저장소의 결과 파일로 다시 계산할 수 없습니다(README 에도 그렇게 적어 뒀습니다).
#   대조 도구는 이 열을 건너뜁니다. 기록 자체가 틀렸는지는 발표 자료로만 확인할 수 있습니다.
#
# K18 (정규화 세기별 AUC) - 문서가 인용하지 않는 값.
#   `c_sensitivity_loocv_auc` 는 C 를 0.01~100 으로 바꿔 본 민감도 분석 결과이고, README 는
#   "C 를 바꿔도 결론이 바뀌지 않는다" 는 문장만 싣고 숫자를 옮기지 않았습니다. 숫자를 표로
#   싣거나 C=1.0 이 최고라는 성질을 검사하면 덮입니다.


# ── 실행 ────────────────────────────────────────────────────────────

def repo_files():
    r = subprocess.run(["git", "-C", str(ROOT), "ls-files", "--cached", "--others",
                        "--exclude-standard"], capture_output=True, text=True, encoding="utf-8")
    if r.returncode == 0 and r.stdout.strip():
        return [f for f in r.stdout.splitlines() if f.strip()]
    skip = {".git", "__pycache__", ".venv"}
    out = []
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in skip]
        for f in files:
            out.append(os.path.relpath(os.path.join(base, f), ROOT).replace("\\", "/"))
    return out


def make_copy(files):
    tmp = tempfile.mkdtemp(prefix="keystroke_selftest_")
    for rel in files:
        src = ROOT / rel
        if not src.is_file():
            continue
        dst = Path(tmp) / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    return tmp


def run_check(tmp):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    r = subprocess.run([sys.executable, str(Path(tmp) / "evaluation" / "check_report_numbers.py")],
                       cwd=tmp, env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=600)
    return r.returncode, r.stdout + r.stderr


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    files = repo_files()
    base = make_copy(files)
    try:
        rc, out = run_check(base)
        if rc != 0:
            print("바꾸지 않은 상태에서 이미 어긋남이 보고됩니다:")
            print(out[-1500:])
            return 1
    finally:
        shutil.rmtree(base, ignore_errors=True)

    rows = []
    for cid, desc, mutate, expect in CASES:
        tmp = make_copy(files)
        try:
            mutate(tmp)
            rc, out = run_check(tmp)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        first = next((ln.strip(" -") for ln in out.splitlines() if ln.startswith("  - ")), "")
        rows.append((cid, desc, expect, "잡힘" if rc else "덮이지 않음", first[:56] or "-"))

    width = max(len(d) for _, d, *_ in rows)
    print("대조 도구 역방향 시험: 일부러 어긋나게 바꿨을 때의 결과\n")
    print(f"{'ID':4s} {'바꾼 내용':{width}s} {'기대':10s} {'관측':10s} 첫 보고 내용")
    for cid, desc, expect, got, first in rows:
        print(f"{cid:4s} {desc:{width}s} {expect:10s} {got:10s} {first}")

    wrong = [r for r in rows if r[2] != r[3]]
    caught = sum(1 for r in rows if r[3] == "잡힘")
    print(f"\n{len(rows)}개 중 {caught}개를 대조가 잡아냈습니다. 기대와 다른 사례 {len(wrong)}개.")
    for cid, desc, expect, got, _ in wrong:
        print(f"  - {cid} {desc}: 기대 {expect}, 관측 {got}")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
