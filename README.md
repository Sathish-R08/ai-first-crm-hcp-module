# AI-First CRM — HCP Interaction Log

## What this is (what reviewers expect)

- **AI-first logging:** the rep describes the HCP visit in **chat**; the backend **extracts structured fields** and the **left form updates** (read-only for most fields; **interaction type** is a dropdown).
- **Corrections without retyping:** short follow-ups (e.g. name or sentiment fixes) **patch only the fields that change**.
- **Persistence:** **Save** writes a validated row to **PostgreSQL**; **list** returns saved interactions.
- **Stack:** React + Redux + Vite · FastAPI · LangGraph + Groq · PostgreSQL.

---

## Main idea — end-to-end flow

1. User types in **ChatPanel** → frontend `POST`s **`/api/chat`** (dev) with `message` + current **`currentForm`** from Redux.
2. **`backend/main.py`** calls **`run_agent()`** in **`backend/agent.py`**: a **router** LLM call picks **one** tool, then that tool runs (more LLM calls for JSON extraction or text).
3. Response **`fields`** (camelCase, partial) is merged into Redux **`formSlice`**; **`message`** (and optional **`assistant_variant`**) shows in the chat.
4. User clicks **Save interaction** → **`POST /save`** validates, writes one row, returns the saved record; Redux **resets** the form.

---

## What each main part is

| Piece | What it is |
|--------|------------|
| **`frontend/src/components/ChatPanel.jsx`** | Right panel: chat UI, sends `/chat`, applies `fields` with `updateForm`. |
| **`frontend/src/components/FormPanel.jsx`** | Left panel: read-only form + interaction-type dropdown + **Save**; posts full form to `/save`. |
| **`frontend/src/store/formSlice.js`** | Single Redux object for the whole form (`hcpName`, `date`, `topicsDiscussed`, `sentiment`, `outcomes`, …). |
| **`frontend/src/apiBase.js`** | Base URL: in dev **`/api`** (Vite proxy to FastAPI). |
| **`frontend/vite.config.js`** | Proxies **`/api`** → **`http://127.0.0.1:8000`** so the browser stays same-origin in development. |
| **`backend/main.py`** | FastAPI app: **CORS**, **`POST /chat`**, **`POST /save`**, **`GET /interactions`**, parses dates/times, maps `outcomes` / `followUpActions` into DB columns on save. |
| **`backend/agent.py`** | **LangGraph** graph (router → tool): Groq LLM for routing + **log** / **edit** / **summarize** / **help** / **validate**. |
| **`backend/schemas.py`** | Pydantic models: request/response shapes (camelCase form, snake_case DB read model). |
| **`backend/models.py`** | SQLAlchemy **`Interaction`** table mapping. |
| **`backend/database.py`** | **`DATABASE_URL`**, engine, sessions. |
| **`.env.example`** | Template: copy values into **`backend/.env`** (real secrets stay gitignored). |

**Form fields (Redux keys, camelCase):** `hcpName`, `interactionType`, `date`, `time`, `attendees`, `topicsDiscussed`, `materialsShared`, `sentiment`, `summary`, `outcomes`, `followUpActions` — filled from chat (and dropdown for type) unless empty after reset.

**Env (minimum):** `GROQ_API_KEY`, `DATABASE_URL` in **`backend/.env`**. Optional: `GROQ_MODEL` if the default Groq model changes; `VITE_API_URL` in **`frontend/.env`** only when not using the dev proxy.

---

## Quick start

1. **PostgreSQL** — create a DB (e.g. `hcp_crm`).
2. **Backend** — copy [`.env.example`](.env.example) → `backend/.env` with `GROQ_API_KEY` and `DATABASE_URL`.

```bash
cd backend
python -m venv .venv && .\.venv\Scripts\Activate.ps1   # Windows
pip install -r requirements.txt
python -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload --reload-exclude ".venv"
```

3. **Frontend** — dev server proxies `/api` → port `8000` (see `frontend/vite.config.js`).

```bash
cd frontend
npm install && npm run dev
```

Open the URL Vite prints (e.g. `http://localhost:5173`). Optional: `frontend/.env` with `VITE_API_URL` only if you are not using the dev proxy.

---

## API (main contract)

| Endpoint | Purpose |
|----------|---------|
| `POST /chat` | Body: `message`, optional `currentForm` (camelCase). Returns `fields` (partial updates), `message`, optional `assistant_variant` (`success` for strong log confirmations). |
| `POST /save` | Body: full form + optional `outcomes` / `followUpActions`. Required: `hcpName`, `date`, `interactionType`, `topicsDiscussed`. |
| `GET /interactions` | Newest interactions first. |

OpenAPI: `http://127.0.0.1:8000/docs` when the API is running.

---

## LangGraph — five tools (`backend/agent.py`)

Graph: **router** → one **tool** → END.

| Tool | Use |
|------|-----|
| `log_interaction` | New visit text → structured fields (entities, sentiment, materials, etc.). |
| `edit_interaction` | Corrections → **only changed** keys. |
| `summarize_interaction` | Paragraph summary from current form. |
| `help_interaction` | How to use the screen. |
| `validate_interaction` | Is the form complete enough to save? |

---

## If something breaks

- **Chat / save can’t reach API** — API on `:8000`? Frontend using `/api` in dev?
- **Groq errors** — check `GROQ_API_KEY` and optional `GROQ_MODEL` in `backend/.env`.
- **Save 400** — fill required fields via chat first.
- **Save 503** — PostgreSQL or `DATABASE_URL` wrong.
- **Uvicorn reload loop (Windows)** — keep `--reload-exclude ".venv"`.

---

## License

Use and modify for your organization as needed.
