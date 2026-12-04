"""README 수치 대조 테스트의 역방향 시험.

테스트가 전부 통과한다는 사실만으로는 그 테스트가 무언가를 실제로 막고 있는지 알 수 없다.
이 스크립트는 저장소를 임시 폴더로 복사해 README 나 결과 파일의 값을 한 곳씩 일부러
어긋나게 바꾸고, `tests/test_readme_numbers.py` 를 그대로 돌려 **FAIL 로 보고되는지** 확인한다.
보고되지 않는 변경은 테스트가 덮지 못하는 범위이므로 "덮이지 않음" 으로 남긴다.

원본 파일은 바꾸지 않는다. 각 사례는 임시 폴더에서만 적용된다.

    python tests/selftest_readme_numbers.py
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# (사례 번호, 설명, 바꿀 파일, 찾을 문자열, 바꿀 문자열)
CASES = [
    ("M01", "README 의 참여자 수를 바꿈", "README.md", "공개 타이핑 데이터 85명", "공개 타이핑 데이터 95명"),
    ("M02", "README 상단 핵심 결과의 AUC 를 올림", "README.md", "LOOCV AUC 0.874", "LOOCV AUC 0.904"),
    ("M03", "README 표의 변경 전 LOOCV AUC 를 바꿈", "README.md",
     "| 0.860 (0.766–0.933) |", "| 0.880 (0.766–0.933) |"),
    ("M04", "README 표의 수정 후 민감도를 올림", "README.md", "0.812 / 0.762 / 0.860", "0.812 / 0.862 / 0.860"),
    ("M05", "README 표의 교차검증 안 AUC 를 올림", "README.md", "**0.849 ± 0.105**", "**0.899 ± 0.105**"),
    ("M06", "README 의 순열검정 p 를 느슨하게 바꿈", "README.md", "p = 0.005", "p = 0.05"),
    ("M07", "README 표의 데이터셋 간 검증 값을 바꿈", "README.md", "0.944 / 0.856", "0.844 / 0.856"),
    ("M08", "README 표의 점수 컷오프를 바꿈", "README.md", "66.2 / 52.2", "70.2 / 52.2"),
    ("M09", "결과 파일의 LOOCV AUC 를 낮춤", "results/nested_cv_shap.json",
     '"auc": 0.8743', '"auc": 0.8143'),
    ("M10", "변경 전 결과 파일의 LOOCV AUC 를 바꿈", "results/before_fix/nested_cv_shap.json",
     '"auc": 0.8599', '"auc": 0.8299'),
    ("M11", "임계값 파일의 상단 컷오프를 바꿈", "ml_score_thresholds.json",
     '"upper": 66.2', '"upper": 70.9'),
    ("M12", "결과 파일의 수정 후 특이도를 올림", "results/report_stats.json",
     '"specificity": 0.86', '"specificity": 0.96'),
    ("M13", "결과 파일에서 다른 모델이 더 좋아지게 바꿈", "results/report_stats.json",
     '"loocv_auc": 0.7641', '"loocv_auc": 0.9641'),
]

COPY = ["README.md", "ml_score_thresholds.json"]
COPY_TREES = ["results"]


def run_case(rel: str, old: str, new: str) -> tuple[bool, str]:
    """임시 폴더에서 한 곳만 바꾸고 테스트를 돌려, FAIL 로 보고되는지 돌려준다."""
    tmp = Path(tempfile.mkdtemp(prefix="kdp_selftest_"))
    try:
        (tmp / "tests").mkdir()
        shutil.copy(ROOT / "tests" / "test_readme_numbers.py", tmp / "tests" / "test_readme_numbers.py")
        for name in COPY:
            shutil.copy(ROOT / name, tmp / name)
        for name in COPY_TREES:
            shutil.copytree(ROOT / name, tmp / name)
        target = tmp / rel
        text = target.read_text(encoding="utf-8")
        if old not in text:
            return False, f"바꿀 문자열을 찾지 못했다: {old!r}"
        target.write_text(text.replace(old, new, 1), encoding="utf-8")
        proc = subprocess.run([sys.executable, str(tmp / "tests" / "test_readme_numbers.py")],
                              cwd=str(tmp), capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
        caught = proc.returncode != 0 and "FAIL" in (proc.stdout or "")
        first = next((ln for ln in (proc.stdout or "").splitlines() if ln.startswith("FAIL")), "")
        return caught, first[:80]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    rows = [(cid, desc) + run_case(rel, old, new) for cid, desc, rel, old, new in CASES]
    width = max(len(d) for _, d, *_ in rows)
    print("README 수치 대조 테스트의 역방향 시험\n")
    print(f"{'ID':5s} {'바꾼 내용':{width}s} 결과")
    for cid, desc, caught, detail in rows:
        print(f"{cid:5s} {desc:{width}s} {'잡힘' if caught else '덮이지 않음'}  {detail}")
    bad = [r[0] for r in rows if not r[2]]
    print(f"\n{len(rows)}개 중 {len(rows) - len(bad)}개를 테스트가 잡아냈다. "
          + (f"덮이지 않은 사례 {len(bad)}개: " + ", ".join(bad) if bad else "덮이지 않은 사례 없음."))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
