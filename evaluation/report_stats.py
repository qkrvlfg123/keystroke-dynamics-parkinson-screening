# -*- coding: utf-8 -*-
"""
보고서용 통계와 그림 (요약 CSV 필요)

발표 자료에만 남아 있던 값을 코드로 다시 계산해 results/report_stats.json 에 저장합니다.

  1) 데이터 점검        : 결측, 집단 구성, 데이터셋별 구성
  2) 3피처의 집단 비교  : Mann-Whitney 검정, 효과 크기, 피처 간 상관과 VIF
  3) 피처를 하나씩 더했을 때의 LOOCV AUC
  4) 같은 3피처로 6개 모델 LOOCV AUC (부트스트랩 95% 신뢰구간)
  5) 규제 강도 C에 따른 LOOCV AUC, 5겹 · 10겹 AUC
  6) 점수와 3구간 분포, 단일 최적점(Youden)
  7) 데이터 오류 수정 전 · 후 비교 (손 구분 계산이 되지 않은 참여자 1명, data_clean.py)

그림: docs/img/feature_group_distribution.png, model_comparison_loocv.png,
      roc_confusion_matrix.png, score_distribution_cutoff.png

[실행] python evaluation/report_stats.py --csv 4th_FINAL_2nd_summary_variables_subject_85rows.csv
"""
import os
import sys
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
from sklearn.metrics import confusion_matrix, roc_auc_score, roc_curve
from sklearn.model_selection import LeaveOneOut, RepeatedStratifiedKFold, cross_val_predict, cross_val_score
from sklearn.naive_bayes import GaussianNB
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from data_clean import clean_summary, hand_failed_mask  # noqa: E402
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
    ap.add_argument("--raw", default=None, help="원시 키 입력 CSV (선택). 주면 손 구분 실패의 원인과 민감도를 계산")
    args = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    rng = np.random.default_rng(SEED)

    df_raw = pd.read_csv(args.csv)
    zero = hand_failed_mask(df_raw)
    df = clean_summary(df_raw)          # 손 구분 계산이 되지 않은 참여자의 손 관련 지표를 결측으로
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

    # 7) 수정 전 · 후 비교. 수정 전 = CSV 값 그대로(left_cv=0 포함), 컷오프는 results/before_fix 의 값
    def summary(dframe, upper, lower):
        pp = loocv_prob(LogisticRegression(C=1.0, max_iter=5000, random_state=SEED), dframe[FEATURES], y)
        sc = 100 * (1 - pp)
        pr = (pp >= 0.5).astype(int)
        bd = {"안정": sc >= upper, "관찰 필요": (sc < upper) & (sc > lower), "상담 권장": sc <= lower}
        return pp, sc, {
            "loocv_auc": round(float(roc_auc_score(y, pp)), 4), "ci95": boot_ci(y, pp, rng),
            "accuracy": round(float((pr == y).mean()), 3), "sensitivity": round(float(pr[y == 1].mean()), 3),
            "specificity": round(float((1 - pr[y == 0]).mean()), 3),
            "upper": upper, "lower": lower,
            "mean_score_control": round(float(sc[y == 0].mean()), 1), "mean_score_pd": round(float(sc[y == 1].mean()), 1),
            "bands": {k: {"control": int((m & (y == 0)).sum()), "pd": int((m & (y == 1)).sum())} for k, m in bd.items()},
            "score_of_fixed_participant": [round(float(v), 1) for v in sc[zero]],
        }
    with open(os.path.join(ROOT, "results", "before_fix", "ml_score_thresholds.json"), encoding="utf-8") as f:
        th0 = json.load(f)
    _, _, before = summary(df_raw, th0["upper"], th0["lower"])
    p_after, s_after, after = summary(df, up, lo)

    def lcv(dframe):
        a_, b_ = dframe.loc[y == 1, "left_cv"].dropna().values, dframe.loc[y == 0, "left_cv"].dropna().values
        sp_ = np.sqrt(((len(a_) - 1) * a_.var(ddof=1) + (len(b_) - 1) * b_.var(ddof=1)) / (len(a_) + len(b_) - 2))
        return {"mannwhitney_p": float(f"{stats.mannwhitneyu(a_, b_).pvalue:.3g}"), "cohens_d": round(float((a_.mean() - b_.mean()) / sp_), 3),
                "min": round(float(min(a_.min(), b_.min())), 4)}
    hand_cols = [c for c in ("left_cv", "right_cv", "asym_cv", "asym_iqr", "asym_mean", "asym_median", "asym_ratio", "asym_sd_index", "asym_std") if c in df_raw]
    out["fix_before_after"] = {
        "n_fixed": int(zero.sum()), "n_fixed_pd": int(y[zero].sum()),
        "n_keys_of_fixed": [int(v) for v in df_raw.loc[zero, "n_keys"]],
        "hand_columns_as_recorded": {c: (None if pd.isna(v) else float(v)) for c in hand_cols for v in df_raw.loc[zero, c]},
        "before": {**before, "left_cv": lcv(df_raw)}, "after": {**after, "left_cv": lcv(df)},
    }
    print(json.dumps(out["fix_before_after"], ensure_ascii=False))

    # 그림: ROC 곡선과 혼동행렬 (수정 후 모델, LOOCV)
    fig, axes = plt.subplots(1, 2, figsize=(8.4, 3.8), gridspec_kw={"width_ratios": [1.15, 1]})
    ax = axes[0]
    fpr_a, tpr_a, _ = roc_curve(y, p_after)
    ax.plot([0, 1], [0, 1], color=AXIS, lw=1, ls="--")
    ax.plot(fpr_a, tpr_a, color=C1, lw=2.2, label=f"로지스틱 회귀 (AUC {after['loocv_auc']:.3f})")
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.set_aspect("equal")
    ax.set_xlabel("1 - 특이도"); ax.set_ylabel("민감도"); ax.set_title("ROC 곡선 (LOOCV)")
    ax.legend(loc="lower right")
    ax = axes[1]
    cm = confusion_matrix(y, (p_after >= 0.5).astype(int))
    ax.imshow(cm, cmap=matplotlib.colors.LinearSegmentedColormap.from_list("b", ["#cce3fd", "#0e3d7e"]), vmin=0, vmax=cm.max())
    for i in range(2):
        for k in range(2):
            ax.text(k, i, str(cm[i, k]), ha="center", va="center", fontsize=15, fontweight="bold",
                    color="white" if cm[i, k] > cm.max() * 0.55 else INK)
    ax.set_xticks([0, 1]); ax.set_yticks([0, 1])
    ax.set_xticklabels(["대조군으로 예측", "파킨슨으로 예측"], color=INK); ax.set_yticklabels(["실제 대조군", "실제 파킨슨"], color=INK)
    ax.set_title("혼동행렬 (임계값 0.5)"); ax.grid(False)
    for spn in ax.spines.values():
        spn.set_visible(False)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, "roc_confusion_matrix.png"), facecolor="white"); plt.close(fig)

    # 그림: 점수 분포와 3구간 컷오프 (수정 후)
    fig, ax = plt.subplots(figsize=(7.2, 3.4))
    bins = np.linspace(0, 100, 21)
    for m, col, lab in ((y == 0, C1, f"대조군 {int((y == 0).sum())}명"), (y == 1, C2, f"파킨슨 {int((y == 1).sum())}명")):
        ax.hist(s_after[m], bins=bins, histtype="stepfilled", color=col, alpha=0.55, edgecolor=col, linewidth=1.5, label=lab)
    top = ax.get_ylim()[1]
    ax.set_ylim(0, top * 1.18)
    ax.axvline(lo, color=INK2, lw=1, ls="--"); ax.axvline(up, color=INK2, lw=1, ls="--")
    ax.text(lo - 1.2, top * 1.15, f"하한 {lo}\n(상담 권장 경계)", fontsize=8, color=INK2, ha="right", va="top")
    ax.text(up + 1.2, top * 1.15, f"상한 {up}\n(안정 경계)", fontsize=8, color=INK2, ha="left", va="top")
    ax.set_xlabel("건강 점수 = 100 × (1 - 파킨슨 확률), LOOCV"); ax.set_ylabel("참여자 수")
    ax.set_title("점수 분포와 3구간 컷오프")
    ax.legend(loc="upper right")
    fig.savefig(os.path.join(OUT, "score_distribution_cutoff.png"), facecolor="white"); plt.close(fig)

    # 8) 원시 키 입력으로 원인 확인 (선택). 왼손 · 오른손 구분은 소문자 키 이름 기준인데, 해당 참여자의 키 이름은 대문자
    if args.raw:
        rawk = pd.read_csv(args.raw, low_memory=False)
        key = rawk["key"].astype(str)
        cnt = pd.DataFrame({"pID": rawk["pID"], "upper": key.str.fullmatch(r"[A-Z]"), "lower": key.str.fullmatch(r"[a-z]")}).groupby("pID").sum()
        fixed_ids = [int(v) for v in df_raw.loc[zero, "pID"]]
        left_keys, right_keys = set("qwertasdfgzxcvb"), set("yuiophjklnm")
        ok = rawk[(rawk["hold_time"] > 0) & (rawk["hold_time"] < 1)]
        cvf = lambda v: float(v.std(ddof=1) / v.mean()) if len(v) > 1 else float("nan")
        mine = ok[ok["key"].astype(str).str.lower().isin(left_keys)].groupby("pID")["hold_time"].apply(cvf)
        mine_r = ok[ok["key"].astype(str).str.lower().isin(right_keys)].groupby("pID")["hold_time"].apply(cvf)
        chk = df_raw.set_index("pID")[["left_cv"]].join(mine.rename("approx")).drop(index=fixed_ids).dropna()
        approx = {pid: round(float(mine.get(pid, np.nan)), 3) for pid in fixed_ids}
        sens = {}
        for name, val in (("0 (기록된 값)", 0.0), ("결측 (채택)", np.nan), ("근사 재계산값", None)):
            X3 = df_raw[FEATURES].copy()
            for pid in fixed_ids:
                X3.loc[df_raw["pID"] == pid, "left_cv"] = approx[pid] if val is None else val
            p3 = loocv_prob(LogisticRegression(C=1.0, max_iter=5000, random_state=SEED), X3, y)
            sens[name] = {"loocv_auc": round(float(roc_auc_score(y, p3)), 4),
                          "score_of_fixed_participant": [round(float(v), 1) for v in (100 * (1 - p3))[zero]]}
        out["raw_cause_check"] = {
            "fixed_pID": fixed_ids,
            "letter_keys_of_fixed": {str(pid): {"upper": int(cnt.loc[pid, "upper"]), "lower": int(cnt.loc[pid, "lower"])} for pid in fixed_ids},
            "upper_share_other_participants": round(float(cnt.drop(index=fixed_ids)["upper"].sum() / cnt.drop(index=fixed_ids)[["upper", "lower"]].sum().sum()), 4),
            "participants_with_more_upper_than_lower": [int(i) for i in cnt.index[cnt["upper"] > cnt["lower"]]],
            "approx_left_cv_case_insensitive": approx,
            "approx_right_cv_case_insensitive": {pid: round(float(mine_r.get(pid, np.nan)), 3) for pid in fixed_ids},
            "approx_vs_recorded_left_cv_other_participants": {"pearson_r": round(float(np.corrcoef(chk["approx"], chk["left_cv"])[0, 1]), 3),
                                                             "max_abs_diff": round(float((chk["approx"] - chk["left_cv"]).abs().max()), 3)},
            "sensitivity": sens,
        }
        print(json.dumps(out["raw_cause_check"], ensure_ascii=False))

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(json.dumps({k: out[k] for k in out if k != "model_comparison_loocv"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
