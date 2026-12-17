# -*- coding: utf-8 -*-
"""
파킨슨 선별 모델 재검증: Nested CV · 6개 모델 비교 · SHAP

입력 : 참여자 단위 요약 CSV (4th_FINAL_2nd_summary_variables_subject_85rows.csv, 85명)
       - 저장소에는 포함하지 않음. 원자료는 공개 데이터셋 MIT-CS1PD / CS2PD (PhysioNet neuroQWERTY)
출력 : results/nested_cv_shap.json, docs/img/nested_cv_auc.png,
       docs/img/shap_oof_beeswarm.png, docs/img/shap_rf_dependence.png

[검증하려는 것]
  train_model.py의 LOOCV AUC 0.860은 "피처 3개를 같은 85명으로 고른 뒤" 계산한 값입니다.
  피처 선택과 모델 선택이 평가 데이터를 이미 본 상태라 낙관적으로 치우칩니다.
  이 스크립트는 그 편향이 얼마나 되는지를 단계별로 분리해서 잽니다.

  A. 고정 3피처 + 로지스틱 회귀 LOOCV         (기존 수치 재현, 부트스트랩 신뢰구간 추가)
  B. 고정 3피처 + 로지스틱 회귀, 반복 5-fold  (분할 운에 따른 흔들림 확인)
  C. 고정 3피처 + 6개 모델 중 선택을 안쪽 CV에서  (모델 선택 편향만 제거)
  D. 49개 후보 피처에서 선택 + 모델 선택을 모두 안쪽 CV에서  (피처 선택 편향까지 제거)
  E. 데이터셋 간 검증: CS2PD로 학습 → CS1PD로 평가, 그 반대  (수집 조건이 다른 집단으로의 일반화)
  F. 라벨 순열검정: 피처 선택(k=3)을 fold 안에서 하는 로지스틱 회귀에서 라벨을 섞었을 때의 AUC 분포
  G. SHAP: 학습에 쓰지 않은 사람(out-of-fold)에 대해 계산, 선형 모델과 랜덤포레스트 비교

[실행]
    python evaluation/nested_cv_shap.py --csv <요약 CSV 경로>
    (scikit-learn 1.7.2, shap 0.54 에서 확인. CPU로 약 3분)
"""
import argparse
import json
import time
import warnings
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import shap
from sklearn.base import clone
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.feature_selection import SelectKBest, f_classif
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import (GridSearchCV, LeaveOneOut, RepeatedStratifiedKFold,
                                     StratifiedKFold, cross_val_predict)
from sklearn.naive_bayes import GaussianNB
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

warnings.filterwarnings("ignore", category=UserWarning)
plt.rcParams["font.family"] = ["Malgun Gothic", "AppleGothic", "NanumGothic",
                               "Noto Sans CJK KR", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

ROOT = Path(__file__).resolve().parents[1]
IMG = ROOT / "docs" / "img"
RES = ROOT / "results"
SEED = 42

FIXED3 = ["hold_std", "left_cv", "hold_p90"]
# 타이핑에서 계산한 지표만 후보로 씁니다.
# 제외: updrs108(임상 점수), afTap·sTap(별도 태핑 검사), nqScore(원논문 모델의 출력) → 라벨 정보가 새는 변수
NON_TYPING = {"pID", "gt", "dataset", "session_file", "n_keys", "updrs108", "afTap", "sTap", "nqScore"}

N_OUTER_SPLITS, N_OUTER_REPEATS = 5, 10
N_PERM = 200


# ---------------------------------------------------------------------------
# 모델 후보 (README 의 6개 모델 비교에 대응)
# ---------------------------------------------------------------------------
def candidate_grid(with_selection: bool):
    """GridSearchCV용 파라미터 그리드. 파이프라인의 'clf' 단계를 통째로 바꿔 가며 비교합니다."""
    models = [
        {"clf": [LogisticRegression(max_iter=5000, random_state=SEED)], "clf__C": [0.1, 1.0, 10.0]},
        {"clf": [SVC(kernel="rbf", probability=False, random_state=SEED)], "clf__C": [0.1, 1.0, 10.0]},
        {"clf": [RandomForestClassifier(n_estimators=300, min_samples_leaf=3, random_state=SEED)],
         "clf__max_depth": [3, None]},
        {"clf": [GradientBoostingClassifier(n_estimators=100, max_depth=2, learning_rate=0.05,
                                            random_state=SEED)]},
        {"clf": [KNeighborsClassifier()], "clf__n_neighbors": [5, 11]},
        {"clf": [GaussianNB()]},
    ]
    if with_selection:
        for m in models:
            m["select__k"] = [3, 5, 10]
    return models


def base_pipeline(with_selection: bool):
    steps = [("impute", SimpleImputer(strategy="median")), ("scale", StandardScaler())]
    if with_selection:
        # 단변량 F검정으로 상위 k개. 학습 fold 안에서만 계산되므로 평가 fold의 라벨을 보지 않습니다.
        steps.append(("select", SelectKBest(f_classif, k=3)))
    steps.append(("clf", LogisticRegression(max_iter=5000)))
    return Pipeline(steps)


def fixed_lr():
    return Pipeline([("impute", SimpleImputer(strategy="median")), ("scale", StandardScaler()),
                     ("clf", LogisticRegression(C=1.0, max_iter=5000, random_state=SEED))])


def bootstrap_auc_ci(y, p, n=2000, seed=SEED):
    rng = np.random.default_rng(seed)
    vals = []
    idx = np.arange(len(y))
    while len(vals) < n:
        b = rng.choice(idx, len(idx), replace=True)
        if len(np.unique(y[b])) < 2:
            continue
        vals.append(roc_auc_score(y[b], p[b]))
    return float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))


def model_name(est):
    return type(est).__name__


# ---------------------------------------------------------------------------
# Nested CV
# ---------------------------------------------------------------------------
def nested_cv(X, y, feature_names, with_selection: bool, label: str):
    outer = RepeatedStratifiedKFold(n_splits=N_OUTER_SPLITS, n_repeats=N_OUTER_REPEATS, random_state=SEED)
    aucs, chosen_models, chosen_feats = [], [], []
    t0 = time.time()
    for i, (tr, te) in enumerate(outer.split(X, y)):
        inner = StratifiedKFold(n_splits=5, shuffle=True, random_state=SEED + i)
        gs = GridSearchCV(base_pipeline(with_selection), candidate_grid(with_selection),
                          scoring="roc_auc", cv=inner, n_jobs=-1, refit=True)
        gs.fit(X[tr], y[tr])
        best = gs.best_estimator_
        if hasattr(best, "decision_function"):
            s = best.decision_function(X[te])
        else:
            s = best.predict_proba(X[te])[:, 1]
        aucs.append(roc_auc_score(y[te], s))
        chosen_models.append(model_name(best.named_steps["clf"]))
        if with_selection:
            mask = best.named_steps["select"].get_support()
            chosen_feats.extend(np.array(feature_names)[mask].tolist())
    print(f"  [{label}] outer AUC {np.mean(aucs):.3f} ± {np.std(aucs):.3f}  ({time.time() - t0:.0f}s)")
    out = {
        "outer_auc_mean": float(np.mean(aucs)),
        "outer_auc_sd": float(np.std(aucs)),
        "outer_auc_p2_5": float(np.percentile(aucs, 2.5)),
        "outer_auc_p97_5": float(np.percentile(aucs, 97.5)),
        "outer_fold_aucs": [float(a) for a in aucs],
        "chosen_model_counts": pd.Series(chosen_models).value_counts().to_dict(),
    }
    if with_selection:
        n_fits = len(aucs)
        out["feature_selection_frequency"] = (
            pd.Series(chosen_feats).value_counts().div(n_fits).round(3).head(15).to_dict())
    return out


# ---------------------------------------------------------------------------
# 순열검정 (선택 포함 파이프라인, 로지스틱 회귀 · k 고정 3)
# ---------------------------------------------------------------------------
def selection_lr_cv_auc(X, y, seed):
    """피처 선택(k=3)을 fold 안에서 하는 로지스틱 회귀의 5-fold AUC. 순열검정의 통계량."""
    pipe = Pipeline([("impute", SimpleImputer(strategy="median")), ("scale", StandardScaler()),
                     ("select", SelectKBest(f_classif, k=3)),
                     ("clf", LogisticRegression(C=1.0, max_iter=5000))])
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=seed)
    p = cross_val_predict(pipe, X, y, cv=cv, method="predict_proba")[:, 1]
    return roc_auc_score(y, p)


def permutation_test(X, y):
    observed = np.mean([selection_lr_cv_auc(X, y, SEED + r) for r in range(5)])
    rng = np.random.default_rng(SEED)
    null = []
    for b in range(N_PERM):
        yp = rng.permutation(y)
        null.append(selection_lr_cv_auc(X, yp, SEED + b))
    null = np.array(null)
    p = (1 + np.sum(null >= observed)) / (1 + N_PERM)
    return {"observed_auc": float(observed), "null_mean": float(null.mean()),
            "null_p95": float(np.percentile(null, 95)), "null_max": float(null.max()),
            "p_value": float(p), "n_permutations": N_PERM}


# ---------------------------------------------------------------------------
# SHAP (out-of-fold)
# ---------------------------------------------------------------------------
def oof_shap(df, y):
    """5-fold로 나눠, 각 사람의 SHAP을 그 사람을 학습에 쓰지 않은 모델로 계산합니다."""
    X = df[FIXED3].to_numpy()
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=SEED)
    shap_lr = np.zeros_like(X, dtype=float)
    shap_rf = np.zeros_like(X, dtype=float)
    X_imp_all = np.zeros_like(X, dtype=float)
    for tr, te in cv.split(X, y):
        # 로지스틱 회귀: 표준화한 공간에서 LinearExplainer (log-odds 기준)
        lr = fixed_lr().fit(X[tr], y[tr])
        Ztr = lr[:-1].transform(X[tr])
        Zte = lr[:-1].transform(X[te])
        ex = shap.LinearExplainer(lr.named_steps["clf"], Ztr)
        shap_lr[te] = ex.shap_values(Zte)
        X_imp_all[te] = lr.named_steps["impute"].transform(X[te])

        # 랜덤포레스트: 비선형 모델에서도 같은 방향이 나오는지 확인 (TreeExplainer, 확률 기준)
        imp = SimpleImputer(strategy="median").fit(X[tr])
        rf = RandomForestClassifier(n_estimators=500, min_samples_leaf=3, max_depth=4,
                                    random_state=SEED).fit(imp.transform(X[tr]), y[tr])
        sv = shap.TreeExplainer(rf).shap_values(imp.transform(X[te]))
        sv = sv[1] if isinstance(sv, list) else (sv[..., 1] if sv.ndim == 3 else sv)
        shap_rf[te] = sv

    def summary(S):
        mean_abs = np.abs(S).mean(axis=0)
        # 평균은 극단값 몇 명에 끌려갈 수 있어 중앙값도 함께 봅니다
        median_abs = np.median(np.abs(S), axis=0)
        # 방향: 피처 값과 SHAP 값의 순위상관 (양수 = 값이 클수록 PD 쪽)
        direction = [float(pd.Series(X_imp_all[:, j]).corr(pd.Series(S[:, j]), method="spearman"))
                     for j in range(S.shape[1])]
        return {f: {"mean_abs_shap": round(float(m), 4), "median_abs_shap": round(float(md), 4),
                    "direction_spearman": round(d, 3)}
                for f, m, md, d in zip(FIXED3, mean_abs, median_abs, direction)}

    return shap_lr, shap_rf, X_imp_all, {"logistic_oof": summary(shap_lr), "random_forest_oof": summary(shap_rf)}


# ---------------------------------------------------------------------------
# 그림
# ---------------------------------------------------------------------------
def plot_auc(results):
    labels = ["B. 고정 3피처\n로지스틱 · 반복 5-fold", "C. 고정 3피처\n모델 선택 중첩",
              "D. 49개 중 선택\n+ 모델 선택 중첩"]
    data = [results["B_fixed3_lr_repeated_5fold"]["fold_aucs"],
            results["C_nested_model_selection_fixed3"]["outer_fold_aucs"],
            results["D_nested_feature_and_model_selection"]["outer_fold_aucs"]]
    fig, ax = plt.subplots(figsize=(8, 4.8))
    ax.boxplot(data, widths=0.5, showfliers=False)
    rng = np.random.default_rng(0)
    for i, d in enumerate(data, start=1):
        ax.scatter(i + rng.uniform(-0.12, 0.12, len(d)), d, s=12, alpha=0.5, color="#4C72B0")
        ax.text(i, 1.02, f"{np.mean(d):.3f}", ha="center", fontsize=11, fontweight="bold")
    ax.axhline(results["A_fixed3_lr_loocv"]["auc"], ls="--", color="#C44E52", lw=1)
    ax.text(3.45, results["A_fixed3_lr_loocv"]["auc"], f"A. 기존 LOOCV\n{results['A_fixed3_lr_loocv']['auc']:.3f}",
            color="#C44E52", va="center", fontsize=9)
    ax.axhline(0.5, ls=":", color="gray", lw=1)
    ax.set_xticks([1, 2, 3], labels)
    ax.set_ylabel("평가 fold AUC (5-fold × 10회 반복)")
    ax.set_ylim(0.3, 1.08)
    ax.set_title("검증 방식별 AUC — 선택 과정을 교차검증 안에 넣을수록 낮아짐")
    fig.tight_layout()
    fig.savefig(IMG / "nested_cv_auc.png", dpi=150)
    plt.close(fig)


def plot_shap(shap_lr, shap_rf, X_imp):
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.2))
    for ax, S, title in [(axes[0], shap_lr, "로지스틱 회귀 (log-odds)"), (axes[1], shap_rf, "랜덤포레스트 (PD 확률)")]:
        order = np.argsort(np.abs(S).mean(axis=0))
        for row, j in enumerate(order):
            v = X_imp[:, j]
            c = (v - v.min()) / (v.max() - v.min() + 1e-12)
            jitter = np.random.default_rng(j).uniform(-0.15, 0.15, len(v))
            sc = ax.scatter(S[:, j], row + jitter, c=c, cmap="coolwarm", s=14)
        ax.set_yticks(range(len(order)), [FIXED3[j] for j in order])
        ax.axvline(0, color="gray", lw=0.8)
        ax.set_xlabel("SHAP 값 (양수 = PD 쪽으로 밀어 올림)")
        ax.set_title(f"Out-of-fold SHAP — {title}")
    cb = fig.colorbar(sc, ax=axes, fraction=0.025)
    cb.set_label("피처 값 (낮음 → 높음)")
    fig.savefig(IMG / "shap_oof_beeswarm.png", dpi=150, bbox_inches="tight")
    plt.close(fig)

    fig, axes = plt.subplots(1, 3, figsize=(13, 3.6))
    for j, ax in enumerate(axes):
        ax.scatter(X_imp[:, j], shap_rf[:, j], s=14, alpha=0.7, color="#55A868")
        ax.axhline(0, color="gray", lw=0.8)
        ax.set_xlabel(FIXED3[j])
        ax.set_ylabel("SHAP (RF, PD 확률)" if j == 0 else "")
    fig.suptitle("랜덤포레스트 SHAP 의존도 — 피처 값에 따른 기여의 모양 (선형인지, 문턱이 있는지)")
    fig.tight_layout()
    fig.savefig(IMG / "shap_rf_dependence.png", dpi=150)
    plt.close(fig)


# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True, help="참여자 단위 요약 CSV (85명)")
    args = ap.parse_args()

    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from data_clean import clean_summary
    # 손 구분 계산이 되지 않은 참여자 1명의 손 관련 지표를 결측으로 바꿉니다 (data_clean.py 참고)
    df = clean_summary(pd.read_csv(args.csv))
    y = df["gt"].astype(int).to_numpy()
    cand = [c for c in df.columns if c not in NON_TYPING]
    print(f"참여자 {len(df)}명 (PD {y.sum()} / 대조군 {len(y) - y.sum()}), 후보 타이핑 지표 {len(cand)}개")
    IMG.mkdir(parents=True, exist_ok=True)
    RES.mkdir(parents=True, exist_ok=True)

    results = {"n_participants": int(len(df)), "n_pd": int(y.sum()), "n_candidate_features": len(cand),
               "candidate_features": cand}
    X3 = df[FIXED3].to_numpy()
    Xall = df[cand].to_numpy()

    # A. 기존 수치 재현
    p_loo = cross_val_predict(fixed_lr(), X3, y, cv=LeaveOneOut(), method="predict_proba")[:, 1]
    auc_loo = roc_auc_score(y, p_loo)
    lo, hi = bootstrap_auc_ci(y, p_loo)
    results["A_fixed3_lr_loocv"] = {"auc": round(float(auc_loo), 4), "bootstrap_95ci": [round(lo, 3), round(hi, 3)]}
    print(f"  [A] LOOCV AUC {auc_loo:.3f} (95% CI {lo:.3f}~{hi:.3f})")

    # B. 반복 5-fold
    rskf = RepeatedStratifiedKFold(n_splits=5, n_repeats=10, random_state=SEED)
    fold_aucs = []
    for tr, te in rskf.split(X3, y):
        m = fixed_lr().fit(X3[tr], y[tr])
        fold_aucs.append(roc_auc_score(y[te], m.predict_proba(X3[te])[:, 1]))
    results["B_fixed3_lr_repeated_5fold"] = {"auc_mean": float(np.mean(fold_aucs)), "auc_sd": float(np.std(fold_aucs)),
                                             "fold_aucs": [float(a) for a in fold_aucs]}
    print(f"  [B] 반복 5-fold AUC {np.mean(fold_aucs):.3f} ± {np.std(fold_aucs):.3f}")

    # C, D. Nested CV
    results["C_nested_model_selection_fixed3"] = nested_cv(X3, y, FIXED3, False, "C 모델 선택만 중첩")
    results["D_nested_feature_and_model_selection"] = nested_cv(Xall, y, cand, True, "D 피처+모델 선택 중첩")

    # E. 데이터셋 간 검증 (고정 3피처 로지스틱)
    cross = {}
    for train_ds, test_ds in [("MIT-CS2PD", "MIT-CS1PD"), ("MIT-CS1PD", "MIT-CS2PD")]:
        tr = (df["dataset"] == train_ds).to_numpy()
        te = (df["dataset"] == test_ds).to_numpy()
        m = fixed_lr().fit(X3[tr], y[tr])
        cross[f"{train_ds}->{test_ds}"] = {
            "n_train": int(tr.sum()), "n_test": int(te.sum()), "pd_in_test": int(y[te].sum()),
            "auc": round(float(roc_auc_score(y[te], m.predict_proba(X3[te])[:, 1])), 4)}
    results["E_cross_dataset_fixed3_lr"] = cross
    print(f"  [E] 데이터셋 간: {cross}")

    # F. 순열검정
    print(f"  [F] 순열검정 {N_PERM}회 ...")
    results["F_permutation_selection_inside_cv"] = permutation_test(Xall, y)
    print(f"      {results['F_permutation_selection_inside_cv']}")

    # G. SHAP
    shap_lr, shap_rf, X_imp, shap_summary = oof_shap(df, y)
    results["G_shap"] = shap_summary
    print(f"  [G] SHAP {json.dumps(shap_summary, ensure_ascii=False)}")

    plot_auc(results)
    plot_shap(shap_lr, shap_rf, X_imp)
    with open(RES / "nested_cv_shap.json", "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f"저장: {RES / 'nested_cv_shap.json'}")


if __name__ == "__main__":
    main()
