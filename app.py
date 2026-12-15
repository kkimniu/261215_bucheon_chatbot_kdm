"""심리상담 챗봇 '마음이' — 웹 버전 (Streamlit)
실행: streamlit run app.py
"""
import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(page_title="마음이 · 심리상담 챗봇", page_icon="🌿")

# Streamlit 페이지는 기본 언어가 영어(lang="en")라서 Chrome 이 한국어 글을 '번역' 하며 망가뜨린다
# (예: '마음이' → '마음', '들어 드릴게요' → '가열하세요')
# → 페이지 언어를 한국어로 지정하고 자동 번역을 끈다
components.html("""
<script>
  const doc = window.parent.document;
  doc.documentElement.lang = "ko";
  doc.documentElement.setAttribute("translate", "no");
  doc.documentElement.classList.add("notranslate");
  if (!doc.querySelector('meta[name="google"]')) {
    const meta = doc.createElement("meta");
    meta.name = "google";
    meta.content = "notranslate";
    doc.head.appendChild(meta);
  }
</script>
""", height=0)

# 읽기 편한 말풍선 스타일 (반투명 배경 → 라이트·다크 모드 모두 글자가 잘 보임)
st.markdown("""
<style>
/* 말풍선 공통 */
[data-testid="stChatMessage"] {
    border-radius: 16px;
    padding: 0.9rem 1.1rem;
    margin-bottom: 0.7rem;
}
/* 글자 크기 · 줄 간격 · 문단 간격 */
[data-testid="stChatMessageContent"] p,
[data-testid="stChatMessageContent"] li {
    font-size: 1.03rem;
    line-height: 1.85;
}
[data-testid="stChatMessageContent"] p { margin-bottom: 0.7rem; }
[data-testid="stChatMessageContent"] p:last-child { margin-bottom: 0; }
/* 언어 설정용 빈 iframe · 말풍선 구분용 표시는 화면에서 숨김 */
[data-testid="stElementContainer"]:has(iframe[height="0"]) { display: none; }
[data-testid="stElementContainer"]:has(.mark-user),
[data-testid="stElementContainer"]:has(.mark-assistant) { display: none; }

/* 마음이 — 왼쪽, 연한 초록 */
[data-testid="stChatMessage"]:has(.mark-assistant) {
    background: rgba(46, 160, 90, 0.09);
    border: 1px solid rgba(46, 160, 90, 0.25);
    margin-right: 10%;
}
/* 나 — 오른쪽, 연한 파랑, 아바타도 오른쪽 */
[data-testid="stChatMessage"]:has(.mark-user) {
    background: rgba(60, 120, 220, 0.09);
    border: 1px solid rgba(60, 120, 220, 0.25);
    flex-direction: row-reverse;
    margin-left: 10%;
}
</style>
""", unsafe_allow_html=True)

# API 키가 없으면 빈 화면 대신 안내 문구를 보여 준다
try:
    import core
except SystemExit as e:
    st.error(f"🔑 {e}")
    st.stop()

AVATAR = {"user": "🙂", "assistant": "🌿"}


# ─────────────────────────────────────────────
# 상태 (새로고침 전까지 유지되는 값)
# ─────────────────────────────────────────────
def reset():
    st.session_state.messages = core.new_messages()  # AI 에게 보내는 대화 기록
    st.session_state.crisis = set()       # 위기 표현이 나온 메시지 번호
    st.session_state.start_mood = None    # 시작 기분 점수
    st.session_state.started = False      # 기분 입력을 마치고 대화 시작했는지
    st.session_state.result = None        # 마무리 결과 (기분 변화 · 요약)


if "messages" not in st.session_state:
    reset()
S = st.session_state


def bubble(role):
    """말풍선 만들기. 언어 설정과 상관없이 CSS 로 '나 / 마음이' 를 구분하도록
    보이지 않는 표시(mark-user / mark-assistant)를 넣어 둔다"""
    box = st.chat_message(role, avatar=AVATAR[role])
    box.markdown(f'<span class="mark-{role}"></span>', unsafe_allow_html=True)
    return box


def crisis_box():
    lines = "\n".join(f"- **{name}** : {num}" for name, num in core.HOTLINES)
    st.error(f"**지금 많이 힘드시군요. 혼자 견디지 않으셔도 됩니다.**\n\n24시간 언제든 전화할 수 있어요.\n\n{lines}", icon="📞")


def drop_last():
    """답변을 못 받은 질문을 기록에서 뺀다 (위기 표시 번호도 함께 지움)"""
    S.crisis.discard(len(S.messages) - 1)
    S.messages.pop()


def reply():
    """마지막 사용자 메시지에 대한 AI 답변을 말풍선에 스트리밍으로 출력"""
    with bubble("assistant"):
        try:
            text = st.write_stream(core.stream_ai(S.messages, on_switch=lambda m: st.toast(m, icon="🔄")))
            answer = core.check_answer(text)
        except core.EmptyAnswer:
            drop_last()
            st.warning("지금은 이 이야기에 답하기가 어려워요. 다른 표현으로 다시 들려주시겠어요?")
            return
        except Exception as e:
            drop_last()
            st.error(f"AI 응답을 받지 못했습니다: {e}")
            return
    S.messages.append({"role": "assistant", "content": answer})


# ─────────────────────────────────────────────
# 사이드바
# ─────────────────────────────────────────────
with st.sidebar:
    st.header("🌿 마음이")
    st.caption(f"사용 모델 : {core.current_model()}")

    if S.started and not S.result:
        st.subheader("상담 마치기")
        end_mood = st.slider("지금 기분은 몇 점인가요?", 1, 10, S.start_mood or 5)
        if st.button("마무리하기", width="stretch"):
            with st.spinner("오늘 대화를 정리하고 있어요..."):
                S.result = {
                    "end_mood": end_mood,
                    "summary": core.summarize(S.messages),
                }
            st.rerun()

    if st.button("새 대화 시작", width="stretch"):
        reset()
        st.rerun()

    st.divider()
    st.subheader("📞 도움이 필요할 때")
    for name, num in core.HOTLINES:
        st.markdown(f"**{name}** : {num}")
    st.caption("※ 이 챗봇은 연습용이며 전문 상담을 대신하지 않습니다.")


# ─────────────────────────────────────────────
# 본문
# ─────────────────────────────────────────────
st.title("🌿 마음이")
st.caption("편하게 마음속 이야기를 들려주세요. 따뜻하게 들어 드릴게요.")

# 1) 시작 전: 오늘 기분 점수
if not S.started:
    with st.container(border=True):
        st.markdown("#### 오늘 기분은 1~10 점 중 몇 점인가요?")
        mood = st.slider("기분 점수", 1, 10, 5, label_visibility="collapsed")
        col1, col2 = st.columns(2)
        if col1.button("이 점수로 시작하기", type="primary", width="stretch"):
            S.started, S.start_mood = True, mood
            S.messages.append({"role": "user", "content": f"오늘 제 기분 점수는 10점 만점에 {mood}점이에요."})
            st.rerun()
        if col2.button("건너뛰기", width="stretch"):
            S.started = True
            st.rerun()
    st.stop()

# 2) 지금까지의 대화 보여주기 (시스템 프롬프트 제외)
for i, m in enumerate(S.messages[1:], start=1):
    with bubble(m["role"]):
        st.markdown(m["content"])
    if i in S.crisis:
        crisis_box()

# 기분 점수만 보내고 아직 답이 없으면 → 답변 생성
if S.messages[-1]["role"] == "user" and not S.result:
    reply()

# 3) 마무리 결과
if S.result:
    end, start = S.result["end_mood"], S.start_mood
    with st.container(border=True):
        st.markdown("#### 오늘의 상담을 마쳤어요")
        if start:
            c1, c2 = st.columns(2)
            c1.metric("시작 기분", f"{start}점")
            c2.metric("지금 기분", f"{end}점", delta=end - start)
            st.write(core.mood_comment(start, end))
        if S.result["summary"]:
            st.info(f"📝 **오늘의 대화** : {S.result['summary']}")
        st.success("이야기 들려주셔서 고마워요. 오늘도 수고 많으셨어요. 🌿")
    st.stop()

# 4) 입력창
if prompt := st.chat_input("마음속 이야기를 적어 주세요"):
    with bubble("user"):
        st.markdown(prompt)
    S.messages.append({"role": "user", "content": prompt})

    # 위기 표현이면 상담 전화번호부터 보여주기
    if core.is_crisis(prompt):
        S.crisis.add(len(S.messages) - 1)
        crisis_box()

    reply()
