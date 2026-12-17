# -*- coding: utf-8 -*-
"""
보고서용 그림 (results/nested_cv_shap.json 만 읽음, 데이터 CSV 불필요)

  docs/img/feature_selection_freq.png   단계 D에서 피처가 뽑힌 비율 (50번 중)
  docs/img/model_selection_counts.png   단계 C · D에서 안쪽 CV가 고른 모델
  docs/img/shap_mean_vs_median.png      out-of-fold SHAP의 평균과 중앙값 (로지스틱 회귀)
  docs/img/nested_cv_auc.png            검증 방식별 AUC 분포 (nested_cv_shap.py 가 만든 그림을 같은 값으로 다시 그림)

[실행] python evaluation/report_figures.py
"""
import os
import json

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "img")
FINAL3 = ["hold_std", "left_cv", "hold_p90"]

C1, C2, C3, C4 = "#257de0", "#f47230", "#00b894", "#f2a600"
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
plt.rcParams.update({
    "font.family": ["Malgun Gothic", "AppleGothic", "NanumGothic",
                    "Noto Sans CJK KR", "DejaVu Sans"],   # Windows 기본 한글 글꼴. 다른 OS에서는 설치된 한글 글꼴 이름으로 바꿀 것
    "axes.unicode_minus": False, "figure.dpi": 150, "savefig.dpi": 150, "savefig.bbox": "tight",
    "axes.edgecolor": AXIS, "axes.labelcolor": INK2, "axes.titlecolor": INK,
    "axes.titlesize": 11, "axes.titleweight": "bold", "axes.titlelocation": "left",
    "axes.labelsize": 9, "xtick.color": INK2, "ytick.color": INK2, "xtick.labelsize": 8.5, "ytick.labelsize": 8.5,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6, "axes.axisbelow": True,
    "legend.frameon": False, "legend.fontsize": 8.5,
})


def save(fig, name):
    fig.savefig(os.path.join(OUT, name), facecolor="white")
    plt.close(fig)
    print("그림 저장:", name)


def main():
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(ROOT, "results", "nested_cv_shap.json"), encoding="utf-8") as f:
        r = json.load(f)

    # 1) 단계 D 피처 선택 비율. 최종 3피처는 주황, 나머지는 파랑
    freq = r["D_nested_feature_and_model_selection"]["feature_selection_frequency"]
    names = sorted(freq, key=freq.get)
    vals = [freq[n] * 100 for n in names]
    fig, ax = plt.subplots(figsize=(6.2, 4.0))
    ax.barh(names, vals, height=0.66, color=[C2 if n in FINAL3 else C1 for n in names])
    for n, v in zip(names, vals):
        ax.text(v + 1.2, n, f"{v:.0f}%", va="center", fontsize=8.5, color=INK)
    ax.barh([np.nan], [np.nan], color=C2, label="최종 모델의 3피처")
    ax.barh([np.nan], [np.nan], color=C1, label="그 밖의 후보")
    ax.legend(loc="lower right")
    ax.set_xlim(0, 112); ax.set_xlabel("바깥 폴드 50번 중 뽑힌 비율 (%)")
    ax.set_title("피처 선택을 교차검증 안에서 했을 때 뽑힌 비율")
    ax.tick_params(axis="y", labelcolor=INK)
    ax.grid(axis="y", visible=False)
    save(fig, "feature_selection_freq.png")

    # 2) 안쪽 CV가 고른 모델
    label = {"LogisticRegression": "로지스틱 회귀", "SVC": "SVM", "GaussianNB": "가우시안 NB",
             "KNeighborsClassifier": "KNN", "RandomForestClassifier": "랜덤포레스트",
             "GradientBoostingClassifier": "그래디언트\n부스팅"}
    order = ["LogisticRegression", "SVC", "GaussianNB", "KNeighborsClassifier",
             "RandomForestClassifier", "GradientBoostingClassifier"]
    c = r["C_nested_model_selection_fixed3"]["chosen_model_counts"]
    d = r["D_nested_feature_and_model_selection"]["chosen_model_counts"]
    x = np.arange(len(order)); w = 0.38
    fig, ax = plt.subplots(figsize=(6.6, 3.2))
    for off, src, col, lab in ((-w / 2, c, C1, "C. 3피처 고정, 모델만 선택"), (w / 2, d, C2, "D. 피처와 모델 모두 선택")):
        v = [src.get(k, 0) for k in order]
        ax.bar(x + off, v, width=w - 0.03, color=col, label=lab)
        for xi, vi in zip(x + off, v):
            ax.text(xi, vi + 0.6, str(vi), ha="center", va="bottom", fontsize=8.5, color=INK)
    ax.set_xticks(x); ax.set_xticklabels([label[k] for k in order], color=INK)
    ax.set_ylabel("뽑힌 횟수 (50번 중)"); ax.set_ylim(0, 48)
    ax.set_title("안쪽 교차검증이 고른 모델")
    ax.legend(loc="upper right")
    ax.grid(axis="x", visible=False)
    save(fig, "model_selection_counts.png")

    # 3) out-of-fold SHAP 평균과 중앙값 (로지스틱 회귀)
    s = r["G_shap"]["logistic_oof"]
    feats = ["left_cv", "hold_std", "hold_p90"]
    x = np.arange(len(feats))
    fig, ax = plt.subplots(figsize=(5.6, 3.2))
    for off, key, col, lab in ((-w / 2, "mean_abs_shap", C1, "평균 |SHAP|"), (w / 2, "median_abs_shap", C2, "중앙값 |SHAP|")):
        v = [s[f][key] for f in feats]
        ax.bar(x + off, v, width=w - 0.03, color=col, label=lab)
        for xi, vi in zip(x + off, v):
            ax.text(xi, vi + 0.012, f"{vi:.2f}", ha="center", va="bottom", fontsize=8.5, color=INK)
    ax.set_xticks(x); ax.set_xticklabels(feats, color=INK)
    ax.set_ylabel("|SHAP| (로그 오즈 단위)"); ax.set_ylim(0, 0.92)
    ax.set_title("out-of-fold SHAP — 평균과 중앙값 (로지스틱 회귀)")
    ax.legend(loc="upper right")
    ax.grid(axis="x", visible=False)
    save(fig, "shap_mean_vs_median.png")

    # 4) 검증 방식별 AUC 분포 (바깥 폴드 50개)
    stages = [("B. 고정 3피처\n로지스틱", r["B_fixed3_lr_repeated_5fold"]["fold_aucs"]),
              ("C. 고정 3피처\n모델 선택", r["C_nested_model_selection_fixed3"]["outer_fold_aucs"]),
              ("D. 피처 선택\n+ 모델 선택", r["D_nested_feature_and_model_selection"]["outer_fold_aucs"])]
    loocv = r["A_fixed3_lr_loocv"]["auc"]
    jit = np.random.default_rng(0)
    fig, ax = plt.subplots(figsize=(6.6, 3.8))
    for i, (lab, v) in enumerate(stages):
        v = np.asarray(v, dtype=float)
        ax.boxplot(v, positions=[i], widths=0.5, showfliers=False, patch_artist=True,
                   boxprops=dict(facecolor="white", edgecolor=C1, linewidth=1.5), medianprops=dict(color=C1, linewidth=2),
                   whiskerprops=dict(color=C1), capprops=dict(color=C1))
        ax.scatter(i + jit.uniform(-0.17, 0.17, len(v)), v, s=11, color=C1, alpha=0.5, linewidths=0, zorder=3)
        ax.text(i, 1.035, f"평균 {v.mean():.3f}", ha="center", va="bottom", fontsize=9, fontweight="bold", color=INK)
    ax.axhline(loocv, color=C2, lw=1.2, ls="--")
    ax.text(-0.47, loocv - 0.012, f"A. LOOCV {loocv:.3f}", fontsize=8.5, color=INK, ha="left", va="top")
    ax.axhline(0.5, color=AXIS, lw=1, ls=":")
    ax.set_xticks(range(len(stages))); ax.set_xticklabels([s_[0] for s_ in stages], color=INK)
    ax.set_xlim(-0.5, len(stages) - 0.5); ax.set_ylim(0.42, 1.1)
    ax.set_ylabel("평가 폴드 AUC (5겹 × 10회 반복)")
    ax.set_title("검증 방식별 AUC — 선택 과정을 교차검증 안에 넣을수록 낮아짐")
    ax.grid(axis="x", visible=False)
    save(fig, "nested_cv_auc.png")


if __name__ == "__main__":
    main()
