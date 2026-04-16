import re
from contextlib import asynccontextmanager
from datetime import date, datetime, time

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

import models  # noqa: F401 — register ORM metadata
from agent import INTERACTION_TYPES, SENTIMENT_TYPES, run_agent
from database import Base, engine, get_db
from models import Interaction
from schemas import ChatRequest, ChatResponse, FormStateCamel, InteractionCreate, InteractionRead

load_dotenv()


def _ensure_sentiment_column():
    try:
        insp = inspect(engine)
        if not insp.has_table("interactions"):
            return
        cols = {c["name"] for c in insp.get_columns("interactions")}
        if "sentiment" not in cols:
            with engine.begin() as conn:
                conn.execute(
                    text("ALTER TABLE interactions ADD COLUMN sentiment VARCHAR(32)")
                )
    except Exception:
        pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    _ensure_sentiment_column()
    yield


app = FastAPI(title="AI-First CRM HCP Module", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    # Local dev: any localhost / loopback port (covers alternate Vite ports)
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _form_to_dict(form: FormStateCamel | None) -> dict:
    if form is None:
        return {}
    return form.model_dump()


def _parse_date(s: str) -> date:
    s = (s or "").strip()
    for fmt in (
        "%Y-%m-%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%d/%m/%y",
        "%m/%d/%Y",
        "%m/%d/%y",
    ):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Invalid date: {s}")


def _parse_time(s: str) -> time | None:
    s = (s or "").strip()
    if not s:
        return None
    s = re.sub(r"\s*:\s*", ":", s)
    s = re.sub(r"\s+", " ", s).strip()
    for fmt in ("%H:%M", "%I:%M %p"):
        try:
            return datetime.strptime(s, fmt).time()
        except ValueError:
            continue
    try:
        compact = s.replace(" ", "")
        return datetime.strptime(compact, "%I:%M%p").time()
    except ValueError:
        pass
    try:
        parts = s.split(":")
        if len(parts) >= 2:
            h = int(parts[0])
            rest = parts[1]
            m_str = re.match(r"^(\d+)", rest)
            if m_str:
                m = int(m_str.group(1))
                return time(hour=h % 24, minute=m % 60)
    except (ValueError, IndexError):
        pass
    return None


def _normalize_interaction_create(body: InteractionCreate) -> InteractionCreate:
    """Canonicalize enum-like strings from the UI / AI so save does not 400 on casing."""
    data = body.model_dump()
    it = (data.get("interactionType") or "").strip()
    for t in INTERACTION_TYPES:
        if t.lower() == it.lower():
            data["interactionType"] = t
            break
    sent = (data.get("sentiment") or "").strip()
    if sent:
        sm = {x.lower(): x for x in SENTIMENT_TYPES}
        data["sentiment"] = sm.get(sent.lower(), sent)
    return InteractionCreate(**data)


def _persist_summary_followups(body: InteractionCreate) -> tuple[str | None, str | None]:
    """Map assessment fields into existing columns: outcomes → summary block; follow-ups → follow_up_notes."""
    parts: list[str] = []
    base = (body.summary or "").strip()
    if base:
        parts.append(base)
    out = (body.outcomes or "").strip()
    if out:
        parts.append(f"Outcomes:\n{out}")
    merged = "\n\n".join(parts).strip() or None
    notes = (body.followUpActions or "").strip() or None
    return merged, notes


def _validate_required(body: InteractionCreate) -> None:
    missing = []
    if not body.hcpName.strip():
        missing.append("hcpName")
    if not body.date.strip():
        missing.append("date")
    if not body.interactionType.strip() or body.interactionType not in INTERACTION_TYPES:
        missing.append("interactionType")
    if not body.topicsDiscussed.strip():
        missing.append("topicsDiscussed")
    if missing:
        raise HTTPException(
            status_code=400,
            detail=f"Missing or invalid required fields: {', '.join(missing)}",
        )


@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    try:
        current = _form_to_dict(req.currentForm)
        result = run_agent(req.message, current)
        return ChatResponse(
            tool_used=result["tool_used"],
            fields=result.get("fields") or {},
            message=result.get("message") or "Done.",
            assistant_variant=result.get("assistant_variant"),
        )
    except HTTPException:
        raise
    except Exception as exc:
        err = str(exc)
        low = err.lower()
        if "invalid_api_key" in low or "incorrect api key" in low or "authentication" in low:
            raise HTTPException(
                status_code=401,
                detail=(
                    "Groq API key was rejected. In backend/.env set GROQ_API_KEY=your_key "
                    "(no quotes or spaces around the value), save, restart uvicorn."
                ),
            ) from exc
        if "model" in low and (
            "does not exist" in low
            or "decommission" in low
            or "invalid model" in low
            or "unknown model" in low
        ):
            raise HTTPException(
                status_code=502,
                detail=(
                    f"{err[:800]} — Set GROQ_MODEL in backend/.env to an active id from "
                    "https://console.groq.com/docs/models (example: llama-3.1-8b-instant), then restart uvicorn."
                ),
            ) from exc
        raise HTTPException(
            status_code=502,
            detail=f"Chat agent error: {err[:2000]}",
        ) from exc


@app.post("/save", response_model=InteractionRead)
def save_interaction(body: InteractionCreate, db: Session = Depends(get_db)):
    body = _normalize_interaction_create(body)
    _validate_required(body)
    try:
        d = _parse_date(body.date)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    t = _parse_time(body.time)
    summary_merged, follow_notes = _persist_summary_followups(body)
    row = Interaction(
        hcp_name=body.hcpName.strip(),
        interaction_type=body.interactionType.strip(),
        date=d,
        time=t,
        attendees=body.attendees or None,
        topics_discussed=body.topicsDiscussed.strip(),
        materials_shared=body.materialsShared or None,
        sentiment=(body.sentiment or "").strip() or None,
        summary=summary_merged,
        follow_up_date=None,
        follow_up_notes=follow_notes,
    )
    try:
        db.add(row)
        db.commit()
        db.refresh(row)
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail=(
                "Database error while saving. Confirm PostgreSQL is running and "
                "DATABASE_URL in backend/.env matches your database."
            ),
        ) from exc
    return _row_to_read(row)


def _row_to_read(row: Interaction) -> InteractionRead:
    """Map SQLAlchemy row → API schema. ORM `created_at` is datetime; API exposes ISO string."""
    ca = row.created_at
    created_at: str | None = ca.isoformat() if ca is not None and hasattr(ca, "isoformat") else None
    return InteractionRead(
        id=row.id,
        hcp_name=row.hcp_name,
        interaction_type=row.interaction_type,
        date=row.date,
        time=row.time,
        attendees=row.attendees,
        topics_discussed=row.topics_discussed,
        materials_shared=row.materials_shared,
        sentiment=row.sentiment,
        summary=row.summary,
        follow_up_date=row.follow_up_date,
        follow_up_notes=row.follow_up_notes,
        created_at=created_at,
    )


@app.get("/interactions", response_model=list[InteractionRead])
def list_interactions(db: Session = Depends(get_db)):
    try:
        rows = (
            db.query(Interaction)
            .order_by(Interaction.created_at.desc())
            .all()
        )
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail="Could not read interactions from the database. Check DATABASE_URL and PostgreSQL.",
        ) from exc
    return [_row_to_read(r) for r in rows]
