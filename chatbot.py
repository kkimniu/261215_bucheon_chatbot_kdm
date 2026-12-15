"""심리상담 챗봇 '마음이' — 터미널 버전
실행: python chatbot.py
"""
import os
import sys
import unicodedata
import core

# Windows 한글 인코딩(cp949) 환경에서 이모지(🌿 등)를 출력하다 꺼지지 않도록
# 출력할 수 없는 글자는 ? 로 바꿔서 출력한다
for stream in (sys.stdout, sys.stderr):
    stream.reconfigure(errors="replace")

# ─────────────────────────────────────────────
# 화면 꾸미기: 색 · 줄바꿈
# ─────────────────────────────────────────────
USE_COLOR = sys.stdout.isatty()  # 파일로 저장할 땐 색 코드를 빼기
if USE_COLOR and os.name == "nt":
    os.system("")  # Windows 터미널에서 색 코드(ANSI) 켜기


def color(text, code):
    return f"\033[{code}m{text}\033[0m" if USE_COLOR else text


ME = color("나 ›", "1;96")          # 밝은 하늘색 굵게
BOT = color("🌿 마음이", "1;92")    # 밝은 초록색 굵게
DIM = "90"                           # 회색
WIDTH = 60                           # 한 줄 최대 너비 (한글 1글자 = 2칸)
INDENT = "   "                       # 답변 들여쓰기


def text_width(s):
    """화면에서 차지하는 칸 수 (한글·이모지는 2칸)"""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


class WrapPrinter:
    """스트리밍으로 들어오는 글자를 단어 단위로 모아서
    - 화면 폭(WIDTH)을 넘으면 줄바꿈 + 들여쓰기
    - 문장이 끝나면(. ? !) 줄바꿈
    - AI 의 빈 줄(문단 구분)은 빈 줄 하나로
    - **굵게** 같은 마크다운 기호는 빼고 출력한다"""

    def __init__(self):
        self.col = 0       # 현재 줄에 출력된 칸 수
        self.word = ""     # 모으는 중인 단어
        self.blank = True  # 바로 앞 줄이 빈 줄인지

    def feed(self, text):
        for ch in text:
            if ch == "\n":
                # 줄바꿈만 하고 빈 줄은 넣지 않는다
                # (이미 문장마다 줄을 바꾸므로 AI 의 문단 빈 줄까지 넣으면 너무 띄엄띄엄해짐)
                self._flush_word()
                if self.col > 0:
                    self._newline()
            elif ch == " ":
                self._flush_word()
            else:
                self.word += ch

    def close(self):
        self._flush_word()
        if self.col > 0:
            self._newline()

    def _newline(self):
        print(flush=True)
        self.col = 0
        self.blank = False

    def _flush_word(self):
        w = self.word.replace("**", "").replace("__", "")
        self.word = ""
        if not w:
            return
        if w in ("-", "*"):
            w = "•"
        if self.col > 0 and self.col + 1 + text_width(w) > WIDTH:
            self._newline()
        if self.col == 0:
            print(INDENT, end="")
            self.col = len(INDENT)
        else:
            print(" ", end="")
            self.col += 1
        print(w, end="", flush=True)
        self.col += text_width(w)
        self.blank = False
        # 문장 끝이면 줄바꿈 (단, '1.' 같은 번호 목록은 제외)
        if w[-1] in ".?!" and not w[:-1].isdigit():
            self._newline()


def say(text):
    """완성된 글을 마음이 말투(들여쓰기·줄바꿈)로 출력"""
    p = WrapPrinter()
    p.feed(text)
    p.close()


# ─────────────────────────────────────────────
# 대화
# ─────────────────────────────────────────────
EXIT_WORDS = ["exit", "quit", "종료"]


def crisis_message():
    line = "─" * 44
    rows = [
        line,
        " 지금 많이 힘드시군요. 혼자 견디지 않으셔도 됩니다.",
        " 24시간 언제든 전화할 수 있어요.",
        *[f"   📞 {name} : {num}" for name, num in core.HOTLINES],
        line,
    ]
    return "\n" + "\n".join(color(r, "91") for r in rows)  # 빨간색


def ask_mood(question):
    """기분 점수를 1~10 숫자로만 받는다. Enter 면 None (건너뛰기)"""
    while True:
        mood = input(question).strip()
        if not mood:
            return None
        if mood.isdigit() and 1 <= int(mood) <= 10:
            return int(mood)
        print(color("  1부터 10 사이의 숫자로 입력해 주세요. (건너뛰려면 Enter)", "93"))


def notify_switch(msg):
    print(color(f"\n[알림] {msg}", "93"))


def talk(messages, text):
    """내 말을 기록에 추가 → AI 답변을 스트리밍 출력 → 답변도 기록에 추가.
    실패하면 질문을 기록에서 빼서 대화 기록이 꼬이지 않게 한다."""
    messages.append({"role": "user", "content": text})
    pieces = []
    printer = WrapPrinter()
    try:
        for piece in core.stream_ai(messages, on_switch=notify_switch):
            if not pieces:
                print(f"\n{BOT}")
            printer.feed(piece)  # 받는 즉시 출력 → 타이핑 효과
            pieces.append(piece)
        printer.close()
        answer = core.check_answer("".join(pieces))
    except core.EmptyAnswer:
        messages.pop()
        print(f"\n{BOT}")
        say("지금은 이 이야기에 답하기가 어려워요. 다른 표현으로 다시 들려주시겠어요?")
        return
    except Exception as e:
        messages.pop()
        print(color(f"\n[오류] AI 응답을 받지 못했습니다: {e}", "91"))
        return

    messages.append({"role": "assistant", "content": answer})


def finish(messages, start_mood):
    print(color("\n" + "─" * 50, DIM))
    end_mood = ask_mood("지금 기분은 몇 점인가요? (1~10, 건너뛰려면 Enter) › ")

    if start_mood and end_mood:
        arrow = color(f"{start_mood}점 → {end_mood}점", "1")
        print(f"\n📊 기분 변화  {arrow}")
        say(core.mood_comment(start_mood, end_mood))

    summary = core.summarize(messages)
    if summary:
        print("\n📝 오늘의 대화")
        say(summary)

    print(f"\n{BOT}")
    say("이야기 들려주셔서 고마워요. 오늘도 수고 많으셨어요.")


def main():
    print(color("=" * 50, DIM))
    print(color(" 🌿 심리상담 챗봇 '마음이'", "1;92"))
    print(" 편하게 마음속 이야기를 들려주세요.")
    print(color(" ※ 이 챗봇은 전문 상담을 대신하지 않습니다.", DIM))
    print(color(f" 종료: {', '.join(EXIT_WORDS)}   |   모델: {core.current_model()}", DIM))
    print(color("=" * 50, DIM))

    # 대화 기록 (시스템 프롬프트로 시작)
    messages = core.new_messages()

    # 시작할 때 오늘 기분 점수 물어보기
    start_mood = ask_mood("\n오늘 기분은 몇 점인가요? (1~10, 건너뛰려면 Enter) › ")
    if start_mood:
        talk(messages, f"오늘 제 기분 점수는 10점 만점에 {start_mood}점이에요.")

    # 대화 반복
    while True:
        q = input(f"\n{ME} ").strip()
        if not q:
            continue
        if q.lower() in EXIT_WORDS:
            finish(messages, start_mood)
            break

        # 위기 표현이면 상담 전화번호부터 보여주기
        if core.is_crisis(q):
            print(crisis_message())

        talk(messages, q)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        # Ctrl+C 나 입력 종료 시 에러 화면 없이 끝내기
        print(f"\n\n{BOT}")
        say("대화를 마칠게요. 언제든 다시 찾아와 주세요.")
