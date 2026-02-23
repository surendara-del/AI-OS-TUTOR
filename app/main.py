import os
import re
import json
import uuid
import asyncio
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .agents import assessment, instruction, adaptation, feedback
from .utils.openai_client import chat_completion_stream

app = FastAPI()
BASE_DIR = os.path.dirname(__file__)
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))
app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")

# In-memory session store
SESSIONS: dict = {}


def get_session(request: Request):
    sid = request.cookies.get("sid")
    if sid and sid in SESSIONS:
        return sid, SESSIONS[sid]
    sid = str(uuid.uuid4())
    SESSIONS[sid] = {"progress": {}, "level": None, "chats": {}}
    return sid, SESSIONS[sid]


# ─────────────────────────────────────────────────────────────────────────────
# Quiz JSON parser
# ─────────────────────────────────────────────────────────────────────────────
def _parse_quiz_json(raw: str) -> list[dict]:
    cleaned = re.sub(r"```(?:json)?", "", raw).strip().rstrip("`").strip()
    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            for key in ("questions", "quiz", "data"):
                if key in data and isinstance(data[key], list):
                    data = data[key]
                    break
        if not isinstance(data, list):
            return []
        questions = []
        for item in data:
            if not isinstance(item, dict):
                continue
            question = item.get("question") or item.get("Question") or ""
            choices_raw = item.get("choices") or item.get("options") or item.get("Choices") or {}
            if isinstance(choices_raw, list):
                choices = {}
                for c in choices_raw:
                    if isinstance(c, str):
                        match = re.match(r"^([A-Da-d])[.):\s]+(.+)$", c.strip())
                        if match:
                            choices[match.group(1).upper()] = match.group(2).strip()
                    elif isinstance(c, dict):
                        k = (c.get("key") or c.get("label") or "").strip().upper()
                        v = c.get("text") or c.get("value") or ""
                        if k:
                            choices[k] = v
            else:
                choices = {str(k).upper(): str(v) for k, v in choices_raw.items()}
            answer = str(item.get("answer") or item.get("correct") or item.get("answer_key") or "")
            questions.append({"question": question, "choices": choices, "answer": answer})
        return questions
    except Exception:
        return []


# ─────────────────────────────────────────────────────────────────────────────
# Score extractor
# ─────────────────────────────────────────────────────────────────────────────
def _extract_score(result_text: str) -> int:
    cleaned = re.sub(r"```(?:json)?", "", result_text).strip().rstrip("`").strip()
    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            for key in ("score", "Score", "total_score", "percentage"):
                if key in data:
                    return max(0, min(100, int(data[key])))
    except Exception:
        pass
    for token in result_text.split():
        token = token.strip(".,;:\"'")
        if token.endswith('%'):
            try:
                return max(0, min(100, int(token.rstrip('%'))))
            except ValueError:
                pass
    nums = re.findall(r'\b(\d{1,3})\b', result_text)
    for n in nums:
        val = int(n)
        if 0 <= val <= 100:
            return val
    return 50


# ─────────────────────────────────────────────────────────────────────────────
# Routes
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    sid, sess = get_session(request)
    resp = templates.TemplateResponse("index.html", {
        "request": request, "units": syllabus.units, "sid": sid
    })
    resp.set_cookie("sid", sid)
    return resp


# ── Diagnostic ───────────────────────────────────────────────────────────────

@app.get("/diagnostic", response_class=HTMLResponse)
async def diagnostic(request: Request):
    sid, sess = get_session(request)
    units_list = [u.title for u in syllabus.units]
    raw_quiz   = await assessment.generate_diagnostic(units_list)
    questions  = _parse_quiz_json(raw_quiz)
    sess["diagnostic_quiz_raw"]  = raw_quiz
    sess["diagnostic_questions"] = questions
    resp = templates.TemplateResponse("diagnostic.html", {
        "request": request, "quiz": raw_quiz, "questions": questions,
    })
    resp.set_cookie("sid", sid)
    return resp


@app.post("/diagnostic/submit")
async def diagnostic_submit(request: Request):
    sid, sess = get_session(request)
    form    = await request.form()
    answers = {k: v for k, v in form.items()}

    quiz_raw = sess.get("diagnostic_quiz_raw", "")
    result   = await assessment.evaluate_answers(quiz_raw, json.dumps(answers))
    score    = _extract_score(result)

    if score < 50:
        level = "K1-K2"
    elif score < 80:
        level = "K3-K4"
    else:
        level = "K5-K6"

    sess["level"] = level
    sess["diagnostic_result"] = {"score_text": result, "score": score, "level": level}

    # Clear previous chat history so the new session starts fresh
    sess["chats"] = {}

    resp = RedirectResponse(url=f"/study/diagnostic?score={score}", status_code=303)
    resp.set_cookie("sid", sid)
    return resp


@app.get("/diagnostic/result", response_class=HTMLResponse)
async def diagnostic_result(request: Request):
    sid, sess   = get_session(request)
    res         = sess.get("diagnostic_result", {"score": 0, "level": "K1-K2", "score_text": ""})
    lessons     = sess.get("lessons", [])
    return templates.TemplateResponse("diagnostic_result.html", {
        "request": request, "result": res, "lessons": lessons, "units": syllabus.units,
    })


@app.get("/learn", response_class=HTMLResponse)
async def learn(request: Request):
    sid, sess = get_session(request)
    res       = sess.get("diagnostic_result", {"score": 0, "level": "K1-K2", "score_text": ""})
    lessons   = sess.get("lessons", [])
    if not lessons:
        level       = sess.get("level") or "K1-K2"
        unit_titles = [(u.id, u.title) for u in syllabus.units]
        lessons_raw = await asyncio.gather(
            *[instruction.generate_instruction(title, level) for _, title in unit_titles]
        )
        lessons = [
            {"id": uid, "title": title, "content": content}
            for (uid, title), content in zip(unit_titles, lessons_raw)
        ]
        sess["lessons"] = lessons
    return templates.TemplateResponse("diagnostic_result.html", {
        "request": request, "result": res, "lessons": lessons, "units": syllabus.units,
    })


# ── Study / Chat Mode ─────────────────────────────────────────────────────────

@app.get("/study/diagnostic", response_class=HTMLResponse)
async def study_diagnostic(request: Request, score: int = 0):
    """Study mode launched right after the diagnostic quiz."""
    sid, sess = get_session(request)
    level     = sess.get("level") or "K1-K2"
    res       = sess.get("diagnostic_result", {"score": score, "level": level})

    # Build the tutor system prompt
    system_prompt = (
        f"You are Agent Aadhi, a warm and expert AI tutor for Operating Systems. "
        f"The student just completed a diagnostic quiz and scored {res.get('score', score)}/100. "
        f"Their assigned cognitive level is {level} (Bloom's Taxonomy). "
        f"Your job is to teach ALL 5 units of the OS syllabus in a conversational way, "
        f"adapting explanations to their level. Start by summarising their performance warmly, "
        f"tell them their level, and immediately begin teaching Unit I - Operating Systems Overview "
        f"with a clear explanation, a real-world example, and one quick check-in question. "
        f"Keep messages concise and engaging, like a smart tutor in a 1-on-1 session. "
        f"Use emojis sparingly to make it friendly. "
        f"The 5 units are: 1) OS Overview, 2) Process Management, "
        f"3) Process Synchronization & Deadlocks, 4) Memory Management, 5) File Management."
    )

    context = {
        "request":    request,
        "mode":       "diagnostic",
        "unit_id":    0,
        "unit_title": "Operating Systems — Full Curriculum",
        "level":      level,
        "score":      res.get("score", score),
        "system_prompt_json": json.dumps(system_prompt),
        "units":      syllabus.units,
    }
    resp = templates.TemplateResponse("study.html", context)
    resp.set_cookie("sid", sid)
    return resp


@app.get("/study/{unit_id}", response_class=HTMLResponse)
async def study_unit(request: Request, unit_id: int):
    """Study mode for a specific unit (after formative quiz)."""
    sid, sess  = get_session(request)
    unit       = next((u for u in syllabus.units if u.id == unit_id), None)
    level      = sess.get("level") or "K1-K2"
    last_res   = sess.get("last_result", {})
    score      = last_res.get("score", 0)

    system_prompt = (
        f"You are Agent Aadhi, a warm and expert AI tutor for Operating Systems. "
        f"The student just completed a quiz on '{unit.title}' and scored {score}/100. "
        f"Their cognitive level is {level} (Bloom's Taxonomy). "
        f"{'They need foundational help — explain from basics with simple analogies.' if score < 50 else 'They have a good base — deepen their understanding with applied concepts.' if score < 80 else 'They are advanced — challenge them with complex scenarios and edge cases.'} "
        f"Start by giving warm, personalised feedback on their score, then immediately begin "
        f"a focused lesson on '{unit.title}'. Use clear structure: concept → example → quick question. "
        f"Keep it conversational and engaging. Use emojis sparingly."
    )

    context = {
        "request":           request,
        "mode":              "unit",
        "unit_id":           unit_id,
        "unit_title":        unit.title,
        "level":             level,
        "score":             score,
        "system_prompt_json": json.dumps(system_prompt),
        "units":             syllabus.units,
    }
    resp = templates.TemplateResponse("study.html", context)
    resp.set_cookie("sid", sid)
    return resp


@app.post("/api/chat/{chat_key}")
async def api_chat(request: Request, chat_key: str):
    """
    Streaming chat endpoint. Returns Server-Sent Events.
    Body JSON: { "message": "user text", "history": [ {role, content}, ... ] }
    """
    sid, sess = get_session(request)
    body      = await request.json()
    user_msg  = body.get("message", "").strip()
    history   = body.get("history", [])   # full conversation so far (from client)
    sys_prompt= body.get("system_prompt", "You are Agent Aadhi, an OS tutor.")

    if not user_msg:
        async def empty():
            yield "data: [DONE]\n\n"
        return StreamingResponse(empty(), media_type="text/event-stream")

    messages = [{"role": "system", "content": sys_prompt}] + history

    async def token_stream():
        async for token in chat_completion_stream(messages, max_tokens=1024, temperature=0.6):
            # SSE format: data: <token>\n\n
            # Escape newlines inside the token so the SSE frame stays intact
            escaped = token.replace("\n", "\\n")
            yield f"data: {escaped}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        token_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        }
    )


# ── Topic / Formative Quiz ────────────────────────────────────────────────────

@app.get("/topic/{unit_id}", response_class=HTMLResponse)
async def topic_view(request: Request, unit_id: int):
    sid, sess = get_session(request)
    unit      = next((u for u in syllabus.units if u.id == unit_id), None)
    level     = sess.get("level") or "K1-K2"
    content   = await instruction.generate_instruction(unit.title, level)
    sess["last_content"] = content
    return templates.TemplateResponse("topic.html", {
        "request": request, "unit": unit, "content": content, "level": level
    })


@app.get("/topic/{unit_id}/quiz", response_class=HTMLResponse)
async def topic_quiz(request: Request, unit_id: int):
    sid, sess = get_session(request)
    unit      = next((u for u in syllabus.units if u.id == unit_id), None)
    raw_quiz  = await assessment.generate_diagnostic([unit.title])
    questions = _parse_quiz_json(raw_quiz)
    sess["current_quiz_raw"] = raw_quiz
    sess["current_questions"] = questions
    return templates.TemplateResponse("quiz.html", {
        "request": request, "unit": unit, "quiz": raw_quiz, "questions": questions,
    })


@app.post("/topic/{unit_id}/quiz/submit")
async def topic_quiz_submit(request: Request, unit_id: int):
    sid, sess  = get_session(request)
    form       = await request.form()
    answers    = {k: v for k, v in form.items()}
    quiz_raw   = sess.get("current_quiz_raw", "")
    result     = await assessment.evaluate_answers(quiz_raw, json.dumps(answers))
    score      = _extract_score(result)
    unit_title = next(u.title for u in syllabus.units if u.id == unit_id)
    adapt      = await adaptation.decide_next_action(score, unit_title)
    feed       = await feedback.generate_feedback(quiz_raw, json.dumps(answers), score)
    sess["last_result"] = {"score": score, "raw": result, "adapt": adapt, "feedback": feed}
    sess["chats"] = {}   # clear old chat
    resp = RedirectResponse(url=f"/study/{unit_id}", status_code=303)
    resp.set_cookie("sid", sid)
    return resp


@app.get("/progress", response_class=HTMLResponse)
async def progress(request: Request):
    sid, sess = get_session(request)
    return templates.TemplateResponse("progress.html", {
        "request": request, "session": sess
    })


# ─────────────────────────────────────────────────────────────────────────────
# Syllabus loader
# ─────────────────────────────────────────────────────────────────────────────
from pathlib import Path

def _load_syllabus():
    p = Path(__file__).parent / "data" / "syllabus.json"
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)

syllabus = type('S', (), {})()
syllabus.units = []
for u in _load_syllabus()["units"]:
    syllabus.units.append(type('U', (), u))
