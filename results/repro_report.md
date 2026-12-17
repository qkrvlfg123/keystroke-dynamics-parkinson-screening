# 재실행 일치 확인 결과

확인 날짜 2026-12-05. 생성 도구 `evaluation/repro_check.py`.

같은 입력으로 두 번 실행해 산출을 비교한 기록. 두 번째 실행은 조건을 하나 바꿈 — `PYTHONHASHSEED` 를 다른 값으로 두고 작업 폴더 경로도 다르게 둡니다.

## 환경

| 항목 | 값 |
| --- | --- |
| python | 3.14.5 |
| sklearn | 1.9.0 |
| numpy | 2.5.0 |
| pandas | 3.0.3 |
| scipy | 1.18.0 |
| joblib | 1.5.3 |

## 비교 결과

- check_report_numbers.py 를 두 조건(PYTHONHASHSEED 0/12345, 서로 다른 작업 폴더)으로 돌려 종료 코드 0 와 출력 일치
- train_model.py 출력 6줄 일치
- ml_score_thresholds.json 6개 항목 일치
- report_stats.json 165개 항목 일치
- 커밋된 results/report_stats.json 과 1/165개 항목이 다름 (커밋 당시 sklearn 1.7.2, 이번 실행 1.9.0)
-     sklearn_version: 커밋 1.7.2 / 이번 1.9.0

## 덮지 못한 범위

- 원시 키 입력 177,513행에서 요약 CSV 85행을 만드는 정제·요약 단계(README 2.2)는 저장소에 코드가 없어 비교 대상이 아닙니다.
- 그림 파일(PNG)은 생성 시각이 바이트에 섞여 재실행마다 달라지므로 비교하지 않습니다.
- `evaluation/nested_cv_shap.py` 는 `shap` 설치가 필요해 이 비교에 넣지 않습니다. 그 산출(`results/nested_cv_shap.json`)은 `evaluation/check_report_numbers.py` 가 문서 수치와 대조합니다.
