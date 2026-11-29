# -*- coding: utf-8 -*-
"""
보고서용 통계와 그림 (요약 CSV 필요)

발표 자료에만 남아 있던 값을 코드로 다시 계산해 results/report_stats.json 에 저장한다.

  1) 데이터 점검        : 결측, 집단 구성, 데이터셋별 구성
  2) 3피처의 집단 비교  : Mann-Whitney 검정, 효과 크기, 피처 간 상관과 VIF
  3) 피처를 하나씩 더했을 때의 LOOCV AUC
  4) 같은 3피처로 6개 모델 LOOCV AUC (부트스트랩 95% 신뢰구간)
  5) 규제 강도 C에 따른 LOOCV AUC, 5겹 · 10겹 AUC
  6) 점수와 3구간 분포, 단일 최적점(Youden)

그림: docs/img/feature_group_distribution.png, docs/img/model_comparison_loocv.png

[실행] python evaluation/report_stats.py --csv 4th_FINAL_2nd_summary_variables_subject_85rows.csv
"""
import os
import json
import argparse

import numpy as np
import pandas as pd
import sklearn
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy import stats
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.metrics import roc_auc_score, roc_curve
from sklearn.model_selection import LeaveOneOut, RepeatedStratifiedKFold, cross_val_predict, cross_val_score
from sklearn.naive_bayes import GaussianNB
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "img")
FEATURES = ["hold_std", "left_cv", "hold_p90"]
SEED = 42
N_BOOT = 2000

C1, C2 = "#257de0", "#f47230"
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
plt.rcParams.update({
    "font.family": "Malgun Gothic",   # Windows 기본 한글 글꼴. 다른 OS에서는 설치된 한글 글꼴 이름으로 바꿀 것
    "axes.unicode_minus": False, "figure.dpi": 150, "savefig.dpi": 150, "savefig.bbox": "tight",
    "axes.edgecolor": AXIS, "axes.labelcolor": INK2, "axes.titlecolor": INK,
    "axes.titlesize": 11, "axes.titleweight": "bold", "axes.titlelocation": "left",
    "axes.labelsize": 9, "xtick.color": INK2, "ytick.color": INK2, "xtick.labelsize": 8.5, "ytick.labelsize": 8.5,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6, "axes.axisbelow": True,
    "legend.frameon": False, "legend.fontsize": 8.5,
})


def pipe(model):
    return Pipeline([("imp", SimpleImputer(strategy="median")), ("sc", StandardScaler()), ("m", model)])


def loocv_prob(model, X, y):
    return cross_val_predict(pipe(model), X, y, cv=LeaveOneOut(), method="predict_proba")[:, 1]


def boot_ci(y, p, rng):
    idx, vals = np.arange(len(y)), []
    for _ in range(N_BOOT):
        b = rng.choice(idx, len(idx), replace=True)
        if y[b].min() != y[b].max():
            vals.append(roc_auc_score(y[b], p[b]))
    return [round(float(np.percentile(vals, 2.5)), 3), round(float(np.percentile(vals, 97.5)), 3)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    ap.add_argument("--out", default=os.path.join(ROOT, "results", "report_stats.json"))
    args = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    rng = np.random.default_rng(SEED)

    df = pd.read_csv(args.csv)
    y = df["gt"].astype(str).str.lower().isin(["true", "1"]).astype(int).values
    X = df[FEATURES]
    out = {"sklearn_version": sklearn.__version__, "seed": SEED, "n_boot": N_BOOT}

    # 1) 데이터 점검
    out["data_check"] = {
        "n_rows": int(len(df)), "n_columns": int(df.shape[1]), "n_pd": int(y.sum()), "n_control": int((1 - y).sum()),
        "duplicate_pID": int(df["pID"].duplicated().sum()) if "pID" in df else None,
        "missing_in_3_features": {f: int(df[f].isna().sum()) for f in FEATURES},
        "by_dataset": {str(k): {"n": int(len(g)), "n_pd": int(y[g.index].sum())} for k, g in df.groupby("dataset")} if "dataset" in df else None,
    }

    # 2) 집단 비교, 상관, VIF
    comp = {}
    for f in FEATURES:
        a, b = df.loc[y == 1, f].dropna().values, df.loc[y == 0, f].dropna().values
        u = stats.mannwhitneyu(a, b, alternative="two-sided")
        sp = np.sqrt(((len(a) - 1) * a.var(ddof=1) + (len(b) - 1) * b.var(ddof=1)) / (len(a) + len(b) - 2))
        comp[f] = {"median_pd": round(float(np.median(a)), 4), "median_control": round(float(np.median(b)), 4),
                   "mean_pd": round(float(a.mean()), 4), "mean_control": round(float(b.mean()), 4),
                   "mannwhitney_p": float(f"{u.pvalue:.3g}"), "welch_t_p": float(f"{stats.ttest_ind(a, b, equal_var=False).pvalue:.3g}"),
                   "cohens_d": round(float((a.mean() - b.mean()) / sp), 3),
                   "auc_single_feature": round(float(roc_auc_score(y[df[f].notna().values], df[f].dropna().values)), 3),
                   "pointbiserial_r": round(float(stats.pointbiserialr(y[df[f].notna().values], df[f].dropna().values)[0]), 3)}
    Xf = X.fillna(X.median())
    vif = {}
    for f in FEATURES:
        others = [g for g in FEATURES if g != f]
        r2 = LinearRegression().fit(Xf[others], Xf[f]).score(Xf[others], Xf[f])
        vif[f] = round(float(1 / (1 - r2)), 2)
    out["features"] = {"group_comparison": comp, "vif_among_3": vif,
                       "spearman": {f"{a} vs {b}": round(float(stats.spearmanr(Xf[a], Xf[b])[0]), 3)
                                    for i, a in enumerate(FEATURES) for b in FEATURES[i + 1:]}}

    fig, axes = plt.subplots(1, 3, figsize=(8.4, 3.3))
    jit = np.random.default_rng(0)
    for ax, f in zip(axes, FEATURES):
        for i, (lab, col) in enumerate((("대조군", C1), ("파킨슨", C2))):
            v = df.loc[y == i, f].dropna().values
            ax.boxplot(v, positions=[i], widths=0.5, showfliers=False, patch_artist=True,
                       boxprops=dict(facecolor="white", edgecolor=col, linewidth=1.5), medianprops=dict(color=col, linewidth=2),
                       whiskerprops=dict(color=col), capprops=dict(color=col))
            ax.scatter(i + jit.uniform(-0.16, 0.16, len(v)), v, s=11, color=col, alpha=0.6, linewidths=0, zorder=3)
        ax.set_xticks([0, 1]); ax.set_xticklabels([f"대조군\n(n={int((y == 0).sum())})", f"파킨슨\n(n={int((y == 1).sum())})"], color=INK)
        ax.set_title(f"{f}  (p={comp[f]['mannwhitney_p']:.2g}, d={comp[f]['cohens_d']:.2f})", fontsize=9.5)
        ax.grid(axis="x", visible=False)
    axes[0].set_ylabel("값 (hold_std · hold_p90은 초, left_cv는 비율)")
    fig.suptitle("3개 피처의 집단별 분포 (점: 참여자, p: Mann-Whitney, d: Cohen's d)", x=0.01, ha="left", fontsize=11, fontweight="bold", color=INK)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, "feature_group_distribution.png"), facecolor="white"); plt.close(fig)

    # 3) 피처를 하나씩 더했을 때
    inc = {}
    for k in (["hold_std"], ["hold_std", "left_cv"], ["hold_std", "left_cv", "hold_p90"]):
        inc[" + ".join(k)] = round(float(roc_auc_score(y, loocv_prob(LogisticRegression(C=1.0, random_state=SEED), df[k], y))), 4)
    out["incremental_loocv_auc"] = inc

    # 4) 6개 모델
    models = {"로지스틱 회귀": LogisticRegression(C=1.0, random_state=SEED),
              "RBF-SVM": SVC(probability=True, random_state=SEED),
              "가우시안 NB": GaussianNB(),
              "KNN (k=5)": KNeighborsClassifier(),
              "랜덤포레스트": RandomForestClassifier(n_estimators=300, random_state=SEED),
              "그래디언트 부스팅": GradientBoostingClassifier(random_state=SEED)}
    comp_m, probs = {}, {}
    for name, m in models.items():
        p = loocv_prob(m, X, y); probs[name] = p
        comp_m[name] = {"loocv_auc": round(float(roc_auc_score(y, p)), 4), "ci95": boot_ci(y, p, rng)}
        print(name, comp_m[name], flush=True)
    out["model_comparison_loocv"] = comp_m
    out["model_comparison_note"] = "모델 설정은 기본값(랜덤포레스트만 트리 300개). 발표 당시 설정은 남아 있지 않아 값이 다를 수 있음"

    order = sorted(comp_m, key=lambda k: comp_m[k]["loocv_auc"])
    fig, ax = plt.subplots(figsize=(6.4, 3.0))
    for i, k in enumerate(order):
        a, (lo, hi) = comp_m[k]["loocv_auc"], comp_m[k]["ci95"]
        col = C2 if k == "로지스틱 회귀" else C1
        ax.plot([lo, hi], [i, i], color=col, lw=2, solid_capstyle="round")
        ax.plot(a, i, "o", color=col, ms=7, mec="white", mew=1.5)
        ax.text(hi + 0.008, i, f"{a:.3f}  ({lo:.3f}–{hi:.3f})", va="center", fontsize=8.5, color=INK)
    ax.axvline(0.5, color=AXIS, lw=1, ls="--")
    ax.set_yticks(range(len(order))); ax.set_yticklabels(order, color=INK)
    ax.set_xlim(0.45, 1.12); ax.set_xticks([0.5, 0.6, 0.7, 0.8, 0.9])
    ax.set_xlabel("LOOCV AUC (점: 추정값, 선: 부트스트랩 95% 신뢰구간)")
    ax.set_title("같은 3피처로 비교한 6개 모델")
    ax.grid(axis="y", visible=False)
    fig.savefig(os.path.join(OUT, "model_comparison_loocv.png"), facecolor="white"); plt.close(fig)

    # 5) C 민감도, K겹
    out["c_sensitivity_loocv_auc"] = {str(c): round(float(roc_auc_score(y, loocv_prob(LogisticRegression(C=c, random_state=SEED), X, y))), 4)
                                      for c in (0.01, 0.1, 1.0, 10.0, 100.0)}
    kf = {}
    for k in (5, 10):
        s = cross_val_score(pipe(LogisticRegression(C=1.0, random_state=SEED)), X, y, scoring="roc_auc",
                            cv=RepeatedStratifiedKFold(n_splits=k, n_repeats=20, random_state=SEED))
        kf[f"{k}-fold x20"] = {"mean": round(float(s.mean()), 4), "sd": round(float(s.std()), 4)}
    out["kfold_auc"] = kf

    # 6) 점수와 3구간
    p = probs["로지스틱 회귀"]
    score = 100 * (1 - p)
    with open(os.path.join(ROOT, "ml_score_thresholds.json"), encoding="utf-8") as f:
        th = json.load(f)
    up, lo = th["upper"], th["lower"]
    pred = (p >= 0.5).astype(int)
    fpr, tpr, thr = roc_curve(y, p)
    j = int(np.argmax(tpr - fpr))
    bands = {"안정": score >= up, "관찰 필요": (score < up) & (score > lo), "상담 권장": score <= lo}
    out["scoring"] = {
        "loocv_auc": round(float(roc_auc_score(y, p)), 4),
        "at_0.5": {"accuracy": round(float((pred == y).mean()), 3), "sensitivity": round(float(pred[y == 1].mean()), 3),
                   "specificity": round(float((1 - pred[y == 0]).mean()), 3)},
        "mean_score_control": round(float(score[y == 0].mean()), 1), "mean_score_pd": round(float(score[y == 1].mean()), 1),
        "upper": up, "lower": lo,
        "bands": {k: {"control": int((m & (y == 0)).sum()), "pd": int((m & (y == 1)).sum())} for k, m in bands.items()},
        "sensitivity_outside_stable": round(float((score[y == 1] < up).mean()), 3),
        "specificity_outside_refer": round(float((score[y == 0] > lo).mean()), 3),
        "youden_score": round(float(100 * (1 - thr[j])), 1), "youden_J": round(float(tpr[j] - fpr[j]), 3),
    }

    # 7) left_cv 가 0으로 기록된 참여자 (좌우 변동계수가 모두 0 = 계산되지 않은 값으로 추정)
    zero = (df["left_cv"] == 0).values
    X2 = X.copy()
    X2.loc[zero, "left_cv"] = np.nan          # 결측으로 두면 파이프라인이 폴드별 중앙값으로 채움
    p2 = loocv_prob(LogisticRegression(C=1.0, random_state=SEED), X2, y)
    s2 = 100 * (1 - p2)
    out["left_cv_zero_check"] = {
        "n_zero": int(zero.sum()), "n_zero_pd": int(y[zero].sum()),
        "n_keys_of_zero_rows": [int(v) for v in df.loc[zero, "n_keys"]] if "n_keys" in df else None,
        "right_cv_of_zero_rows": [float(v) for v in df.loc[zero, "right_cv"]] if "right_cv" in df else None,
        "score_of_zero_rows_as_recorded": [round(float(v), 1) for v in score[zero]],
        "score_of_zero_rows_if_missing": [round(float(v), 1) for v in s2[zero]],
        "loocv_auc_as_recorded": round(float(roc_auc_score(y, p)), 4),
        "loocv_auc_if_missing": round(float(roc_auc_score(y, p2)), 4),
        "left_cv_mannwhitney_p_excluding_zero": float(f"{stats.mannwhitneyu(df.loc[(y == 1) & ~zero, 'left_cv'], df.loc[(y == 0) & ~zero, 'left_cv']).pvalue:.3g}"),
        "left_cv_cohens_d_excluding_zero": None,
    }
    a, b = df.loc[(y == 1) & ~zero, "left_cv"].values, df.loc[(y == 0) & ~zero, "left_cv"].values
    sp = np.sqrt(((len(a) - 1) * a.var(ddof=1) + (len(b) - 1) * b.var(ddof=1)) / (len(a) + len(b) - 2))
    out["left_cv_zero_check"]["left_cv_cohens_d_excluding_zero"] = round(float((a.mean() - b.mean()) / sp), 3)
    print(json.dumps(out["left_cv_zero_check"], ensure_ascii=False))

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(json.dumps({k: out[k] for k in out if k != "model_comparison_loocv"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
