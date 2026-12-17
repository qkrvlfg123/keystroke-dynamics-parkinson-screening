"""
keystroke_letter: 키 입력 리듬 캡처 (양방향 Streamlit 컴포넌트, 빌드 불필요)

브라우저에서 keydown/keyup 을 잡아 각 키의 누름시간(초)과 물리적 키 위치를 raw 스트로크 목록으로
Python 에 돌려줍니다. 3개 피처(hold_std, left_cv, hold_p90) 요약은 logic.summarize_strokes 가 합니다.

반환 dict:
    {
        "submitId": float,          # 제출마다 고유 (app.py 에서 중복 처리 방지)
        "text": str,                # 답장 본문
        "features": [{"h": 누름시간(초), "k": 키}, ...],   # raw 스트로크 목록
        "rhythmScore": int,         # 참고용 휴리스틱 점수 (모델 점수 아님)
        "rawRhythmScore": int,      # rhythmScore 와 같은 값
        "cv": float,
        "avgInterval": float,       # ms
        "pauseCount": int,
        "backspaceCount": int,
        "sampleSize": int,          # 전달한 스트로크 수
    }
"""
import os
import streamlit.components.v1 as components

_FRONTEND_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "frontend")

# 정적 HTML 프런트엔드 (npm 빌드 없이 동작)
_component = components.declare_component("keystroke_letter", path=_FRONTEND_DIR)


def keystroke_letter(date_label, letter_message, already_done=False,
                     font_offset=0, reset_nonce=0, key=None):
    """편지 입력 화면을 렌더링하고, 제출 시 리듬 분석 결과 dict 를 반환합니다."""
    return _component(
        date_label=date_label,
        letter_message=letter_message,
        already_done=already_done,
        font_offset=font_offset,
        reset_nonce=reset_nonce,
        key=key,
        default=None,
    )
