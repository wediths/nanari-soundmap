"""무드 이름 · 색 방향 추천 (2026-12-04)

판(snapshot)의 무드마다 곡 제목 · 가사 태그 · 진하기를 모아 Claude API 에 보내고,
무드 이름과 색 방향 추천을 받는다. 저장 · 공개는 하지 않는다(관리자가 고쳐서 '이름 · 색만 바꿔 새 버전 만들기').

외부로 나가는 값: 곡 제목, 앨범 · 연도, 가사 태그, 진하기 단계, 경계 곡 여부, 지금 무드 이름 · 색 코드 · 색 메모.
음원 파일 · 가사 원문 · 계정 정보는 보내지 않는다.
API 키는 서버 .env 의 ANTHROPIC_API_KEY (없으면 기능을 끈다).
"""
from __future__ import annotations

import json
import os
from collections import Counter

# 관리자 화면에서 고르는 모델. 첫 줄이 기본값
MODELS = [
    {"id": "claude-opus-5-5", "label": "Claude Opus 5.5 (기본, 균형)"},
    {"id": "claude-fable-5-2", "label": "Claude Fable 5.2 (가장 뛰어남, 비쌈 · 느림)"},
    {"id": "claude-sonnet-5-5", "label": "Claude Sonnet 5.5 (빠름)"},
    {"id": "claude-haiku-5-5", "label": "Claude Haiku 5.5 (가장 빠르고 쌈)"},
]
MODEL_IDS = {m["id"] for m in MODELS}
# 안전 판단으로 거절될 때 같은 요청을 다른 모델로 이어 받는 서버 기능(Haiku 는 지원하지 않음)
FALLBACK_OK = {"claude-opus-5-5", "claude-fable-5-2", "claude-sonnet-5-5"}
ENERGY_KO = {1: "잔잔", 2: "중간", 3: "힘참"}

SYSTEM = """당신은 DAY6 팬 사이트 'NANARI SOUND MAP'의 큐레이터입니다.
DAY6 곡들을 소리 · 가사로 묶은 무드(분위기 무리)마다 이름과 색 방향을 제안합니다.

이름 규칙
- '그립고 애틋한', '강렬하고 거친', '신나고 장난스러운'처럼 형용사 두 개를 '~고 ~한' 꼴로 잇는다. 4~10자 안팎.
- 곡이 아니라 분위기를 말한다. 곡 제목 · 앨범 이름 · 멤버 이름을 넣지 않는다.
- 무드끼리 이름이 겹치거나 비슷하게 들리지 않게 한다.
- 번역투 · 과장된 감탄 · 유행어를 쓰지 않는다. 자연스러운 한국어로 쓴다.
- 연주곡 · 인트로가 대부분인 무드는 '인트로 · 연주곡'처럼 내용을 그대로 말해도 된다.
- 지금 이름이 곡들과 잘 맞으면 그대로 두는 것도 좋은 답이다. 이때 keep 을 true 로 한다.

색 방향 규칙
- 디자이너에게 주는 짧은 메모. 예: '차분한 푸른 보라', '따뜻한 주황 노랑'. 6~14자.
- 다른 무드와 색이 구분되게 한다. 다른 무드의 지금 색(아래 자료의 색 코드)과 같은 계열이면 밝기나 색감을 달리 말한다. 색 이름은 한국어로.

화면에서 잘 보이는 색 (서비스 화면 조건)
- 이 색은 지도 위 곡 점 · 봉우리 · 무드 이름표에 쓰인다. 화면 테마는 두 가지이고, 한 색이 두 테마에서 모두 잘 보여야 한다.
  - 어두운 테마: 배경 거의 검정(#0b0c11), 지형 능선은 어두운 회보라(#4a4957).
  - 밝은 테마: 배경 흰색(#ffffff), 지형 능선은 옅은 회색(#c2c4c8).
- 그래서 너무 밝은 색과 너무 어두운 색을 피하고, 중간 밝기에 채도가 분명한 색을 고른다.
  - 피할 색: 흰색에 가까운 파스텔, 아주 옅은 노랑 · 연두 · 하늘색(흰 배경에 묻힘).
  - 피할 색: 검정 · 진한 남색 · 아주 어두운 갈색이나 보라(검은 배경에 묻힘).
  - 피할 색: 채도가 낮은 회색 계열(두 테마의 능선 색과 섞여 보임).
  - 노랑 계열은 흰 배경에서 옅어 보이므로 금색 · 호박색처럼 조금 진한 쪽으로 말한다.
- 예외: 지금 색이 회색 계열이고 무드 성격이 차분하거나 어두우면, 관리자가 일부러 고른 색일 수 있으므로 지금 색 방향을 유지해도 된다.
- 색 방향 메모에는 밝기를 함께 드러낸다(예: '선명한 중간 청록', '진한 호박 노랑').

판단 근거
- '(경계)' 표시가 붙은 곡은 다른 무드와 가까운 곡이라 덜 보고, 나머지 곡의 공통점으로 정한다.
- 가사 태그 빈도와 진하기(잔잔 · 중간 · 힘참) 분포를 함께 본다.
- reason 에는 이름을 고른 근거를 한 문장(40자 안팎)으로, 합니다체로 쓴다."""

SCHEMA = {
    "type": "object",
    "properties": {
        "moods": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "name": {"type": "string"},
                    "color_note": {"type": "string"},
                    "keep": {"type": "boolean"},
                    "reason": {"type": "string"},
                },
                "required": ["id", "name", "color_note", "keep", "reason"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["moods"],
    "additionalProperties": False,
}


class NamerError(Exception):
    pass


def enabled() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def brief(d: dict) -> str:
    """판에서 무드별 자료를 글로 정리한다(보내는 값은 위 docstring 에 적은 것만)."""
    out = []
    for c in d["clusters"]:
        ss = [s for s in d["songs"] if s["cluster"] == c["id"]]
        tags = Counter(t for s in ss for t in (s.get("tags") or []))
        en = Counter(ENERGY_KO.get(s.get("energy"), "?") for s in ss)
        lines = [f"## 무드 {c['id']} · {len(ss)}곡",
                 f"지금 이름: {c.get('name') or '(없음)'} / 지금 색: {c.get('color') or '(없음)'}"
                 f" / 지금 색 메모: {c.get('color_note') or '(없음)'}",
                 "진하기: " + ", ".join(f"{k} {v}" for k, v in en.most_common()),
                 "가사 태그(많은 순): " + ", ".join(f"{k} {v}" for k, v in tags.most_common(12)),
                 "곡:"]
        for s in sorted(ss, key=lambda s: (bool(s.get("edge")), s["title"])):
            lines.append(f"- {s['title']} ({s.get('album') or ''}, {s.get('year') or ''})"
                         f"{' (경계)' if s.get('edge') else ''} · {', '.join(s.get('tags') or [])}")
        out.append("\n".join(lines))
    return "\n\n".join(out)


def _msg(e) -> str:
    """API 오류 본문의 설명만 꺼낸다(키 · 요청 내용은 들어 있지 않음)"""
    b = getattr(e, "body", None)
    if isinstance(b, dict):
        m = (b.get("error") or {}).get("message") if isinstance(b.get("error"), dict) else b.get("message")
        if m:
            return str(m)[:300]
    return str(getattr(e, "message", "") or e)[:300]


NO_CREDIT = "Anthropic 계정의 크레딧이 부족합니다. platform.claude.com 의 Plans & Billing 에서 크레딧을 충전한 뒤 다시 누릅니다."


def _no_credit(e) -> bool:
    return "credit balance" in _msg(e).lower()


def suggest(d: dict, model: str) -> dict:
    if model not in MODEL_IDS:
        raise NamerError("고를 수 없는 모델입니다.")
    if not enabled():
        raise NamerError("서버에 ANTHROPIC_API_KEY 가 없어 추천 기능이 꺼져 있습니다.")
    import anthropic

    client = anthropic.Anthropic(timeout=180.0)
    prompt = (f"무드 {len(d['clusters'])}개의 자료입니다. 무드마다 하나씩, 같은 id 로 답합니다.\n\n" + brief(d))
    kw = dict(model=model, max_tokens=16000, system=SYSTEM,
              messages=[{"role": "user", "content": prompt}],
              output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}})
    try:
        r = None
        if model in FALLBACK_OK:
            try:
                r = client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kw)
            except anthropic.BadRequestError as e:
                # 거절 대비 기능(fallbacks)을 받지 않는 계정 · 모델이면 그 기능 없이 한 번 더
                if _no_credit(e):
                    raise NamerError(NO_CREDIT)
                print(f"[namer] fallbacks 400, 없이 다시: {_msg(e)}", flush=True)
        if r is None:
            r = client.messages.create(**kw)
    except anthropic.AuthenticationError:
        raise NamerError("API 키가 맞지 않습니다. 서버 .env 의 ANTHROPIC_API_KEY 를 확인합니다.")
    except anthropic.PermissionDeniedError:
        raise NamerError("이 API 키로는 고른 모델을 쓸 수 없습니다. 다른 모델을 고릅니다.")
    except anthropic.NotFoundError:
        raise NamerError("모델을 찾지 못했습니다. 다른 모델을 고릅니다.")
    except anthropic.RateLimitError:
        raise NamerError("요청이 많아 잠시 막혔습니다. 조금 뒤 다시 누릅니다.")
    except anthropic.APIStatusError as e:
        print(f"[namer] {model} {e.status_code}: {_msg(e)}", flush=True)
        if _no_credit(e):
            raise NamerError(NO_CREDIT)
        raise NamerError(f"추천 서버 오류입니다 ({e.status_code}): {_msg(e)}")
    except anthropic.APIConnectionError:
        raise NamerError("추천 서버에 연결하지 못했습니다.")
    if r.stop_reason == "refusal":
        raise NamerError("모델이 이 요청에 답하지 않았습니다. 다른 모델로 다시 시도합니다.")
    if r.stop_reason == "max_tokens":
        raise NamerError("답이 길어 끊겼습니다. 다시 시도합니다.")
    text = next((b.text for b in r.content if b.type == "text"), "")
    try:
        moods = json.loads(text)["moods"]
    except (ValueError, KeyError, TypeError):
        raise NamerError("추천 결과를 읽지 못했습니다. 다시 시도합니다.")
    ids = {c["id"] for c in d["clusters"]}
    moods = [m for m in moods if m.get("id") in ids]
    for m in moods:
        m["name"] = str(m.get("name", "")).strip()[:40]
        m["color_note"] = str(m.get("color_note", "")).strip()[:40]
        m["reason"] = str(m.get("reason", "")).strip()[:200]
    u = r.usage
    return {"model": getattr(r, "model", model), "moods": moods,
            "usage": {"input": u.input_tokens, "output": u.output_tokens}}
