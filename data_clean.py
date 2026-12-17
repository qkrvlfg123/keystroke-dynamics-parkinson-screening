# -*- coding: utf-8 -*-
"""
요약 CSV 정리 (학습 · 재검증 · 통계 스크립트 공통)

참여자 1명(pID 1034)은 좌우 손 구분 계산이 되지 않은 채 요약되어 있습니다.
  - left_cv, right_cv 가 모두 0 (변동계수가 정확히 0일 수는 없음)
  - asym_cv, asym_mean, asym_std 는 결측, asym_iqr, asym_median, asym_ratio, asym_sd_index 는 0
0 은 '변동이 전혀 없다'는 뜻으로 읽혀 모델이 강한 안정 신호로 받아들입니다(left_cv 의 계수가 가장 큽니다).
그래서 이런 행의 손 관련 지표를 0 이 아니라 결측으로 바꿉니다. 결측은 파이프라인이 학습 폴드의 중앙값으로 채웁니다.
앱(logic.py)이 계산할 수 없는 값을 결측으로 두는 것과 같은 규칙입니다.

원인: 이 참여자의 원시 키 입력은 키 이름이 대문자로 기록되어 있고(대문자 1,227타, 소문자 13타),
좌우 손 구분은 소문자 키 이름 기준이라 키가 매칭되지 않았습니다 (evaluation/report_stats.py --raw 로 확인).
"""
import numpy as np

HAND_COLUMNS = ["left_cv", "right_cv", "asym_cv", "asym_iqr", "asym_mean", "asym_median",
                "asym_ratio", "asym_sd_index", "asym_std"]


def hand_failed_mask(df):
    """좌우 변동계수가 모두 0인 행 = 손 구분 계산이 되지 않은 행."""
    return ((df["left_cv"] == 0) & (df["right_cv"] == 0)).to_numpy()


def clean_summary(df, verbose=True):
    """손 구분 계산이 되지 않은 행의 손 관련 지표를 결측으로 바꾼 사본을 돌려줍니다."""
    out = df.copy()
    mask = hand_failed_mask(out)
    cols = [c for c in HAND_COLUMNS if c in out.columns]
    out.loc[mask, cols] = np.nan
    if verbose:
        print(f"[data_clean] 손 관련 지표를 결측 처리한 참여자 {int(mask.sum())}명")
    return out
