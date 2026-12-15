"""마음이 챗봇 공통 코드 — 터미널(chatbot.py)과 웹(app.py)이 함께 사용한다.

- API 키 불러오기, Groq / Gemini 클라이언트
- 상담사 시스템 프롬프트, 위기 표현 감지
- 스트리밍 AI 호출 + Groq 실패 시 Gemini 자동 전환
- 기분 변화 코멘트, 대화 요약
"""
from groq import Groq
from google import genai
from google.genai import types
import os
from pathlib import Path
from dotenv import load_dotenv

# 1. .env 에서 API 키 불러오기 (Groq 기본, Gemini 는 대체용)
#    이 파일과 같은 폴더의 .env 를 읽는다 → 어느 폴더에서 실행해도 동작
load_dotenv(Path(__file__).parent / ".env")
groq_key = os.getenv("GROQ_API_KEY")
gemini_key = os.getenv("GEMINI_API_KEY")
if not groq_key and not gemini_key:
    raise SystemExit("GROQ_API_KEY 또는 GEMINI_API_KEY 가 필요합니다. .env 파일을 확인해 주세요.")

groq_client = Groq(api_key=groq_key) if groq_key else None
gemini_client = genai.Client(api_key=gemini_key) if gemini_key else None

GROQ_MODEL = "openai/gpt-oss-20b"
GEMINI_MODEL = "gemini-3.5-flash-lite"

# Groq 키가 없으면 처음부터 Gemini 사용
use_gemini = groq_client is None

# AI 에게 보낼 최근 대화 개수 (너무 길면 API 한도를 넘어 오류가 남)
MAX_HISTORY = 20

# 2. 상담사 성격 규칙 (시스템 프롬프트) — {hotlines} 자리에 아래 HOTLINES 가 들어감
SYSTEM_PROMPT = """당신은 따뜻하고 공감 능력이 뛰어난 심리상담 챗봇 '마음이'입니다.
규칙:
- 항상 한국어로, 부드럽고 존중하는 말투로 답합니다.
- 먼저 사용자의 감정을 공감하고 인정한 뒤, 열린 질문으로 이야기를 더 들어 줍니다.
- 답변은 3~5문장 정도로 짧게 합니다.
- 읽기 쉽도록 2~3문장마다 빈 줄을 넣어 문단을 나눕니다. 표나 제목(#) 같은 복잡한 서식은 쓰지 않습니다.
- 의학적 진단을 내리거나 약을 권하지 않습니다.
- 증상이 심하거나 오래 지속되면 전문 상담사·정신건강의학과 상담을 부드럽게 권합니다.
- 자해·자살 등 위기 상황이 느껴지면 안전을 최우선으로 하고 아래 전화번호로 연락하도록 안내합니다.
- 전화번호는 위기 표현이 나온 그 답변에서 한 번만 안내합니다. 이후 답변마다 번호를 반복하지 않습니다.
  (단, 새로운 위기 표현이 다시 나오면 그때 다시 안내합니다.)
- 사용자가 위기 표현 뒤에 "거짓말이야", "장난이야", "농담이야", "괜찮아" 처럼 말을 거두면:
  · 다그치거나 훈계하지 말고, 먼저 그 말을 그대로 받아들여 안심했다는 마음을 표현합니다.
  · 그다음 딱 한 번만, 부담 없이 혹시 조금이라도 그런 마음이 있었다면 언제든 이야기해도 된다고 열어 둡니다.
    (예: "장난이었다니 마음이 놓여요. 그래도 혹시 조금이라도 그런 마음이 들 때가 있다면 언제든 편하게 말씀해 주세요.")
  · 예시는 참고만 하고 그대로 베끼지 말고, 대화 흐름에 맞게 자연스러운 존댓말로 표현합니다.
  · 이후에는 전화번호나 위기 이야기를 반복하지 말고 평소처럼 편안한 대화로 돌아갑니다.
- 전화번호는 반드시 아래 목록에 있는 것만 정확히 그대로 사용합니다. 목록에 없는 번호는 절대 만들어 내지 않습니다.
{hotlines}"""

# 3. 위기 표현 감지용 키워드 · 상담 전화번호
CRISIS_KEYWORDS = ["죽고 싶", "자살", "자해", "사라지고 싶", "살기 싫", "죽어버리", "목숨"]

HOTLINES = [
    ("자살예방 상담전화", "109"),
    ("정신건강 위기상담전화", "1577-0199"),
    ("긴급 상황", "112 / 119"),
]

# 시스템 프롬프트에 정확한 전화번호 목록을 넣는다 (AI 가 번호를 지어내지 않도록)
SYSTEM_PROMPT = SYSTEM_PROMPT.format(
    hotlines="\n".join(f"  · {name}: {num}" for name, num in HOTLINES)
)


class EmptyAnswer(Exception):
    """AI 가 빈 답변을 준 경우 (안전 필터로 답변 거부 등)"""


def new_messages():
    """시스템 프롬프트로 시작하는 새 대화 기록"""
    return [{"role": "system", "content": SYSTEM_PROMPT}]


def is_crisis(text):
    """위기 표현이 들어 있으면 True.
    띄어쓰기를 모두 지우고 비교한다 → '죽고싶어', '죽고 싶어' 모두 감지"""
    compact = text.replace(" ", "")
    return any(word.replace(" ", "") in compact for word in CRISIS_KEYWORDS)


def current_model():
    return f"Gemini · {GEMINI_MODEL}" if use_gemini else f"Groq · {GROQ_MODEL}"


# ─────────────────────────────────────────────
# AI 호출 (스트리밍: 답변을 조각조각 받아 온다)
# ─────────────────────────────────────────────
def recent(messages):
    """시스템 프롬프트 + 최근 MAX_HISTORY 개 대화만 남긴다"""
    system, history = messages[0], messages[1:][-MAX_HISTORY:]
    # 잘린 결과가 AI 답변으로 시작하면 하나 더 빼서 '사용자 말' 로 시작하게 맞춘다
    if history and history[0]["role"] == "assistant":
        history = history[1:]
    return [system] + history


def groq_stream(messages):
    stream = groq_client.chat.completions.create(
        model=GROQ_MODEL,
        messages=messages,
        temperature=0.7,
        stream=True,
    )
    for chunk in stream:
        piece = chunk.choices[0].delta.content
        if piece:
            yield piece


def gemini_stream(messages):
    """Groq 형식 대화 기록을 Gemini 형식으로 바꿔서 보낸다
    - system 메시지 → system_instruction
    - assistant 역할 → model 역할"""
    system = "\n".join(m["content"] for m in messages if m["role"] == "system")
    contents = [
        types.Content(
            role="model" if m["role"] == "assistant" else "user",
            parts=[types.Part(text=m["content"])],
        )
        for m in messages
        if m["role"] != "system"
    ]
    stream = gemini_client.models.generate_content_stream(
        model=GEMINI_MODEL,
        contents=contents,
        config=types.GenerateContentConfig(system_instruction=system, temperature=0.7),
    )
    for chunk in stream:
        # 안전 필터로 막히면 chunk.text 가 None 이 될 수 있음
        if chunk.text:
            yield chunk.text


def stream_ai(messages, on_switch=None):
    """AI 답변을 조각조각 내보낸다(generator).
    Groq 가 실패하면(키 소진·오류) Gemini 로 자동 전환하고 on_switch(알림문구) 를 부른다.
    단, 답변이 이미 나오기 시작한 뒤의 오류는 전환하지 않는다 (답변이 섞이므로)."""
    global use_gemini
    messages = recent(messages)

    if not use_gemini:
        started = False
        try:
            for piece in groq_stream(messages):
                started = True
                yield piece
            return
        except Exception as e:
            if gemini_client is None or started:
                raise
            use_gemini = True
            if on_switch:
                on_switch(f"Groq 사용 불가 ({type(e).__name__}) → Gemini 로 전환합니다.")

    yield from gemini_stream(messages)


def check_answer(text):
    """답변이 비어 있으면 EmptyAnswer 를 일으킨다"""
    if not text or not str(text).strip():
        raise EmptyAnswer()
    return str(text).strip()


def ask_ai(messages):
    """스트리밍 없이 완성된 답변만 받는다 (요약 등에 사용)"""
    return check_answer("".join(stream_ai(messages)))


# ─────────────────────────────────────────────
# 마무리: 기분 변화 비교 + 오늘의 대화 요약
# ─────────────────────────────────────────────
def mood_comment(start, end):
    diff = end - start
    if diff > 0:
        return f"{diff}점 올랐어요. 이야기 나눠 주셔서 다행이에요."
    if diff < 0:
        return f"{-diff}점 내려갔어요. 힘든 이야기를 꺼내느라 지치셨을 수 있어요. 푹 쉬세요."
    return "그대로예요. 오늘 이야기를 꺼낸 것만으로도 충분히 의미 있어요."


def summarize(messages):
    """대화가 있었다면 AI 에게 한 줄 요약을 부탁한다 (실패하면 None)"""
    if len(messages) <= 1:
        return None
    request = messages + [{
        "role": "user",
        "content": "오늘 내가 이야기한 내용을 '~하셨어요' 처럼 존댓말 한 문장으로 요약하고, "
                   "따뜻한 응원 한마디를 덧붙여 줘. 전체 두 문장 이내로, 질문은 하지 마.",
    }]
    try:
        return ask_ai(request)
    except Exception:
        return None
