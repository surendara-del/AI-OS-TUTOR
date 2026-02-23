# Agent Aadhi — Adaptive Personal Tutor (Operating Systems)

Minimal FastAPI app demonstrating an agentic adaptive tutor for the Operating Systems syllabus.

Getting started

1. Copy `.env.example` to `.env` and set `OPENAI_API_KEY`.
2. Create virtual env and install dependencies:

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

3. Run the app:

```bash
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Endpoints
- `/` — Home and syllabus overview
- `/diagnostic` — Start diagnostic quiz
- `/topic/{unit_id}` — View topic content for assigned cognitive level

Notes
- The app uses your OpenAI API key to generate quizzes, content, and evaluations. Keep your key private.
