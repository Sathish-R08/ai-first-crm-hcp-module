"""
LangGraph agent with 5 tools backed by Groq.
Default model: llama-3.1-8b-instant (override with GROQ_MODEL in .env).
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from typing import Any, TypedDict

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_groq import ChatGroq
from langgraph.graph import END, StateGraph

INTERACTION_TYPES = ("Meeting", "Call", "Email", "Virtual")
SENTIMENT_TYPES = ("Positive", "Neutral", "Negative")


def _canon_interaction_type(val: Any) -> str | None:
    if val is None:
        return None
    s = str(val).strip()
    if not s:
        return None
    for t in INTERACTION_TYPES:
        if t.lower() == s.lower():
            return t
    return None


def _canon_sentiment(val: Any) -> str | None:
    """Map model output like 'positive' / 'POSITIVE' to enum for the form UI."""
    if val is None:
        return None
    s = str(val).strip().lower()
    if not s:
        return None
    mapping = {"positive": "Positive", "neutral": "Neutral", "negative": "Negative"}
    return mapping.get(s)


def _join_detail_phrase(parts: list[str]) -> str:
    if len(parts) == 1:
        return parts[0]
    if len(parts) == 2:
        return f"{parts[0]} and {parts[1]}"
    return ", ".join(parts[:-1]) + ", and " + parts[-1]


def _coalesce_attendees(fields: dict[str, Any]) -> None:
    """If they met one HCP and named them but listed no separate attendees, use HCP as attendee (assessment mock)."""
    hcp = str(fields.get("hcpName") or "").strip()
    if not hcp:
        return
    if not str(fields.get("attendees") or "").strip():
        fields["attendees"] = hcp


def _default_interaction_type(fields: dict[str, Any]) -> None:
    if not str(fields.get("interactionType") or "").strip():
        fields["interactionType"] = "Meeting"


def _follow_up_closing(interaction_type: str) -> str:
    """Closing line matches interaction type (Meeting → meeting, etc.)."""
    it = (interaction_type or "Meeting").strip()
    if it == "Call":
        return (
            "Would you like me to suggest a specific follow-up action, "
            "such as scheduling a **follow-up call**?"
        )
    if it == "Email":
        return (
            "Would you like me to suggest a specific follow-up action, "
            "such as sending a **follow-up email**?"
        )
    if it == "Virtual":
        return (
            "Would you like me to suggest a specific follow-up action, "
            "such as scheduling a **virtual follow-up**?"
        )
    return (
        "Would you like me to suggest a specific follow-up action, "
        "such as scheduling a **meeting**?"
    )


def _log_success_message(fields: dict[str, Any]) -> str:
    it = str(fields.get("interactionType") or "Meeting").strip() or "Meeting"
    bits = ["HCP Name", "Date", "Sentiment", "Materials"]
    if str(fields.get("attendees") or "").strip():
        bits.append("Attendees")
    listed = _join_detail_phrase(bits)
    return (
        "**Interaction logged successfully!** "
        f"The details ({listed}) have been automatically populated based on your summary. "
        f"{_follow_up_closing(it)}"
    )


def _form_has_context(form: dict[str, Any]) -> bool:
    return bool(
        str(form.get("hcpName") or "").strip()
        or str(form.get("topicsDiscussed") or "").strip()
    )


def _looks_like_new_visit_log(user: str) -> bool:
    """True when the user is clearly describing a new interaction (keep log_interaction)."""
    low = user.lower()
    if len(low) > 220:
        return True
    if re.search(
        r"\b(met|visited|saw|called|spoke with|presented|discussed|logged|"
        r"interaction with|visit with|met with)\b",
        low,
    ):
        return True
    if re.search(r"\b(dr\.?|doctor)\s+[a-z]", low) and len(low) > 40:
        return True
    return False


def _router_rule_tool(user: str, form: dict[str, Any]) -> str | None:
    """Deterministic routing for corrections and short follow-ups (avoids wrong log_interaction)."""
    u = (user or "").strip()
    if not u:
        return None
    low = u.lower()
    hasctx = _form_has_context(form)

    correction = re.search(
        r"\b(change|correct|wrong|actually|instead|update|rename|sorry|mistake|"
        r"should\s+be|meant\s+to\s+say|fix|replace)\b",
        low,
    )
    if correction or re.search(r"\bnot\s+.+\s+but\b", low):
        if hasctx or re.search(r"\b(dr\.?|doctor|hcp|name)\b", low):
            return "edit_interaction"

    # "Smith into Sathish" / "Dr Smith to Dr Lee" — short renames only
    name_swap = re.search(r"\b[\w'.-]+\s+(into|to)\s+[\w'.-]+\b", low)
    if name_swap and len(u) < 120 and (hasctx or re.search(r"\b(dr\.?|doctor|hcp|name)\b", low)):
        return "edit_interaction"

    if hasctx and len(u) < 140:
        if re.match(
            r"^\s*(yes|yeah|yep|sure|ok|okay)[,.!\s]*(a\s+)?(meeting|call)\s*!?\s*$",
            low,
        ):
            return "edit_interaction"
        if re.match(
            r"^\s*(yes|yeah|yep|sure|ok|okay)[,.!\s]*(a\s+)?(follow[- ]?up\s+)?(email|e-?mail)\s*!?\s*$",
            low,
        ):
            return "edit_interaction"
        if re.match(
            r"^\s*(yes|yeah|yep|sure|ok|okay)[,.!\s]*(a\s+)?virtual\s*!?\s*$",
            low,
        ):
            return "edit_interaction"
        if low in ("meeting", "call", "email", "virtual"):
            return "edit_interaction"
        if re.fullmatch(r"yes\s*,?\s*meeting\.?", low):
            return "edit_interaction"

    return None


def _infer_interaction_type_from_short_reply(user: str) -> str | None:
    """When the user only affirms a channel (e.g. 'yes meeting'), map to interactionType."""
    low = user.lower().strip()
    if re.match(
        r"^\s*(yes|yeah|yep|sure|ok|okay)[,.!\s]*(a\s+)?meeting\s*!?\s*$",
        low,
    ):
        return "Meeting"
    if re.match(
        r"^\s*(yes|yeah|yep|sure|ok|okay)[,.!\s]*(a\s+)?(call|follow[- ]?up call)\s*!?\s*$",
        low,
    ):
        return "Call"
    if re.match(
        r"^\s*(yes|yeah|yep|sure|ok|okay)[,.!\s]*(a\s+)?(email|e-?mail)\s*!?\s*$",
        low,
    ):
        return "Email"
    if re.match(
        r"^\s*(yes|yeah|yep|sure|ok|okay)[,.!\s]*(a\s+)?virtual\s*!?\s*$",
        low,
    ):
        return "Virtual"
    if low in ("meeting", "call", "email", "virtual"):
        return _canon_interaction_type(low)
    if re.search(r"\bset\s+(to\s+)?a\s+meeting\b", low) or re.fullmatch(
        r"(please\s+)?(schedule|set)\s+(a\s+)?meeting\.?",
        low,
    ):
        return "Meeting"
    return None


def _sync_attendees_if_hcp_renamed(current: dict[str, Any], fields: dict[str, Any]) -> None:
    """If attendees matched the old HCP name, keep them aligned after a rename."""
    if "hcpName" not in fields:
        return
    if "attendees" in fields:
        return
    new_hcp = str(fields.get("hcpName") or "").strip()
    old_hcp = str(current.get("hcpName") or "").strip()
    old_att = str(current.get("attendees") or "").strip()
    if not new_hcp:
        return
    if not old_att or (old_hcp and old_att.lower() == old_hcp.lower()):
        fields["attendees"] = new_hcp


def _edit_field_labels() -> dict[str, str]:
    return {
        "hcpName": "HCP name",
        "interactionType": "Interaction type",
        "date": "Date",
        "time": "Time",
        "attendees": "Attendees",
        "topicsDiscussed": "Topics discussed",
        "materialsShared": "Materials shared",
        "sentiment": "Sentiment",
        "summary": "Summary",
        "outcomes": "Outcomes",
        "followUpActions": "Follow-up actions",
    }


def _edit_success_message(fields: dict[str, Any]) -> str:
    labels = _edit_field_labels()
    parts = [labels[k] for k in fields if k in labels]
    if not parts:
        return "I updated only the fields you mentioned and left the rest unchanged."
    listed = _join_detail_phrase(parts)
    return f"**Updates applied:** {listed}. Everything else is unchanged."


def _infer_sentiment_from_text(text: str) -> str | None:
    """If the LLM omitted sentiment, recover it from common phrases in the user message."""
    t = text.lower()
    for pat in (
        r"(?:sentiment|tone|reaction)\s+(?:was|is|felt|seemed)\s+(positive|neutral|negative)\b",
        r"\b(positive|neutral|negative)\s+sentiment\b",
    ):
        m = re.search(pat, t)
        if m:
            c = _canon_sentiment(m.group(1))
            if c:
                return c
    return None


class AgentState(TypedDict, total=False):
    user_message: str
    current_form: dict[str, Any]
    tool_used: str
    fields: dict[str, Any]
    message: str
    assistant_variant: str


def _get_llm() -> ChatGroq:
    api_key = (os.getenv("GROQ_API_KEY") or "").strip()
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not set in backend/.env")
    model = (os.getenv("GROQ_MODEL") or "llama-3.1-8b-instant").strip()
    return ChatGroq(
        model=model,
        api_key=api_key,
        temperature=0.1,
    )


def _parse_json_object(text: str) -> dict[str, Any]:
    text = text.strip()
    m = re.search(r"\{[\s\S]*\}", text)
    if not m:
        return {}
    try:
        return json.loads(m.group())
    except json.JSONDecodeError:
        return {}


def _llm_json(system: str, user: str) -> dict[str, Any]:
    llm = _get_llm()
    msg = llm.invoke(
        [
            SystemMessage(content=system),
            HumanMessage(content=user),
        ]
    )
    content = msg.content if isinstance(msg.content, str) else str(msg.content)
    return _parse_json_object(content)


def _router(state: AgentState) -> AgentState:
    user = state["user_message"]
    form = state.get("current_form") or {}
    forced = _router_rule_tool(user, form)
    if forced:
        return {"tool_used": forced}

    system = """You are a router for a pharma CRM interaction logging assistant.
Choose exactly ONE tool based on the user message:
- log_interaction: user describes a **new** HCP visit/interaction (who, what, materials, sentiment, date, etc.) in full sentences.
- edit_interaction: user **changes** something already on the form—corrections ("change Smith to Sathish", "wrong date"), short replies to a follow-up ("yes meeting", "yes, call"), or tweaks ("set interaction to Email"). If the form already has an HCP or topics and the message is a small correction, prefer edit_interaction.
- summarize_interaction: user wants a written summary of what is on the form.
- help_interaction: user asks how to use the screen, what to type, general help, or unclear intent.
- validate_interaction: user asks if the form is complete, ready to save, or wants validation.

Examples: "Today I met Dr. Smith..." → log_interaction. "Sorry, HCP name should be Dr. Jones" → edit_interaction. "yes meeting" (after logging) → edit_interaction. "Smith into Sathish" → edit_interaction.

Reply ONLY with compact JSON: {"tool":"<one_of_the_names>"}"""
    data = _llm_json(system, user)
    tool = data.get("tool", "log_interaction")
    if tool not in {
        "log_interaction",
        "edit_interaction",
        "summarize_interaction",
        "help_interaction",
        "validate_interaction",
    }:
        tool = "log_interaction"
    if (
        tool == "log_interaction"
        and _form_has_context(form)
        and not _looks_like_new_visit_log(user)
        and len(user.strip()) < 180
    ):
        tool = "edit_interaction"
    return {"tool_used": tool}


def _form_snapshot(form: dict[str, Any]) -> str:
    return json.dumps(form, ensure_ascii=False)


def _to_12h_display(t_raw: str) -> str:
    """Normalize any '14:30' or '2:30 pm' style string to '02:30 PM' for the form."""
    t = (t_raw or "").strip()
    if not t:
        return t
    s = re.sub(r"\s*:\s*", ":", t)
    s = re.sub(r"\s+", " ", s).strip()
    if re.search(r"(?i)(am|pm)", s):
        for fmt, val in (("%I:%M %p", s), ("%I:%M%p", s.replace(" ", ""))):
            try:
                tt = datetime.strptime(val, fmt).time()
                h12 = tt.hour % 12 or 12
                suf = "PM" if tt.hour >= 12 else "AM"
                return f"{h12:02d}:{tt.minute:02d} {suf}"
            except ValueError:
                continue
        return t
    m24 = re.match(r"^(\d{1,2}):(\d{2})$", s.replace(" ", ""))
    if not m24:
        return t
    h = int(m24.group(1)) % 24
    mi = int(m24.group(2))
    suf = "PM" if h >= 12 else "AM"
    h12 = h % 12 or 12
    return f"{h12:02d}:{mi:02d} {suf}"


def _required_missing(form: dict[str, Any]) -> list[str]:
    missing: list[str] = []
    if not (form.get("hcpName") or "").strip():
        missing.append("HCP Name")
    if not (form.get("date") or "").strip():
        missing.append("Date")
    it = (form.get("interactionType") or "").strip()
    if not it or it not in INTERACTION_TYPES:
        missing.append("Interaction Type")
    if not (form.get("topicsDiscussed") or "").strip():
        missing.append("Topics Discussed")
    return missing


def tool_log_interaction(state: AgentState) -> AgentState:
    user = state["user_message"]
    now = datetime.now()
    today_iso = now.strftime("%Y-%m-%d")
    time_12 = _to_12h_display(now.strftime("%H:%M"))
    system = f"""You extract structured CRM fields from the user's natural language.
Server-local reference clock: today is **{today_iso}**, current time is **{time_12}** (12-hour with AM/PM).

Return ONLY JSON with camelCase keys you can infer (omit unknowns):
{{
  "hcpName": string,
  "interactionType": one of {list(INTERACTION_TYPES)},
  "date": "YYYY-MM-DD" — if the user says "today" or gives no date, use **{today_iso}**; if year is missing, prefer the current year from the reference date,
  "time": "hh:mm AM" or "hh:mm PM" (12-hour) — if they give no time of visit, use **{time_12}**,
  "attendees": string — if they only name the HCP and no separate attendee list, use the same value as hcpName,
  "topicsDiscussed": string (main clinical/business topics discussed),
  "materialsShared": string (comma-separated brochures/samples/etc.),
  "sentiment": one of {list(SENTIMENT_TYPES)} if the user expresses tone (use exact capitalization),
  "summary": string (short CRM narrative if inferable),
  "outcomes": string (key outcomes or agreements if stated),
  "followUpActions": string (next steps / tasks if stated)
}}
Rules: Prefer interactionType and sentiment exactly as listed; if you use lowercase, it will be normalized."""
    data = _llm_json(system, user)
    fields: dict[str, Any] = {}
    for k in (
        "hcpName",
        "interactionType",
        "date",
        "time",
        "attendees",
        "topicsDiscussed",
        "materialsShared",
        "sentiment",
        "summary",
        "outcomes",
        "followUpActions",
    ):
        if k not in data or data[k] in (None, ""):
            continue
        if k == "interactionType":
            c = _canon_interaction_type(data[k])
            if c:
                fields[k] = c
            continue
        if k == "sentiment":
            c = _canon_sentiment(data[k])
            if c:
                fields[k] = c
            continue
        fields[k] = data[k]
    if "sentiment" not in fields:
        blob = user
        if fields.get("topicsDiscussed"):
            blob += " " + str(fields["topicsDiscussed"])
        inferred = _infer_sentiment_from_text(blob)
        if inferred:
            fields["sentiment"] = inferred
    if not str(fields.get("date", "")).strip():
        fields["date"] = today_iso
    if not str(fields.get("time", "")).strip():
        fields["time"] = time_12
    else:
        fields["time"] = _to_12h_display(str(fields["time"]))
    _default_interaction_type(fields)
    _coalesce_attendees(fields)

    filled = bool(
        str(fields.get("hcpName") or "").strip()
        or str(fields.get("topicsDiscussed") or "").strip()
    )
    if filled:
        return {
            "tool_used": "log_interaction",
            "fields": fields,
            "message": _log_success_message(fields),
            "assistant_variant": "success",
        }
    return {
        "tool_used": "log_interaction",
        "fields": fields,
        "message": "I've extracted details from your message and updated the form where possible.",
    }


def tool_edit_interaction(state: AgentState) -> AgentState:
    user = state["user_message"]
    current = state.get("current_form") or {}
    system = f"""The user wants to edit the interaction form without re-entering everything.
Current form (JSON): {_form_snapshot(current)}
Return ONLY JSON with camelCase keys for fields that MUST CHANGE based on the user message.
Allowed keys: hcpName, interactionType, date, time, attendees, topicsDiscussed, materialsShared, sentiment, summary, outcomes, followUpActions.
interactionType must be one of {list(INTERACTION_TYPES)} if present.
sentiment must be one of {list(SENTIMENT_TYPES)} if present.
Dates as YYYY-MM-DD, time as 12-hour with AM/PM (e.g. 07:36 PM) if given.
If they rename the HCP (e.g. Smith to Sathish), set hcpName to the full correct professional name (e.g. Dr. Sathish) and update attendees the same way if attendees matched the old name."""
    data = _llm_json(system, user)
    fields = {k: v for k, v in data.items() if v not in (None, "")}
    if "interactionType" in fields:
        c = _canon_interaction_type(fields["interactionType"])
        if c:
            fields["interactionType"] = c
        else:
            del fields["interactionType"]
    if "sentiment" in fields:
        c = _canon_sentiment(fields["sentiment"])
        if c:
            fields["sentiment"] = c
        else:
            del fields["sentiment"]
    if "time" in fields:
        fields["time"] = _to_12h_display(str(fields["time"]))

    inferred_type = _infer_interaction_type_from_short_reply(user)
    if inferred_type and "interactionType" not in fields:
        fields["interactionType"] = inferred_type

    if "sentiment" not in fields:
        inf_s = _infer_sentiment_from_text(user)
        if inf_s:
            fields["sentiment"] = inf_s

    _sync_attendees_if_hcp_renamed(current, fields)

    if not fields:
        return {
            "tool_used": "edit_interaction",
            "fields": {},
            "message": (
                "I am not sure which field to update. Say what to change—for example the correct "
                "**HCP name** (e.g. change Smith to Dr. Sathish), **interaction type** "
                "(Meeting, Call, Email, Virtual), or **sentiment**."
            ),
        }

    return {
        "tool_used": "edit_interaction",
        "fields": fields,
        "message": _edit_success_message(fields),
    }


def tool_summarize_interaction(state: AgentState) -> AgentState:
    current = state.get("current_form") or {}
    system = f"""Summarize this HCP interaction into one concise professional paragraph for CRM records.
Form JSON: {_form_snapshot(current)}
Return ONLY JSON: {{"summary":"<paragraph>"}}"""
    data = _llm_json(system, "Summarize the form.")
    summary = data.get("summary", "").strip()
    if not summary:
        summary = "Not enough form data to summarize yet. Log more interaction details first."
    return {
        "tool_used": "summarize_interaction",
        "fields": {"summary": summary},
        "message": summary,
    }


def tool_help_interaction(state: AgentState) -> AgentState:
    user = state["user_message"]
    current = state.get("current_form") or {}
    system = f"""You help a field rep using an AI-first CRM log screen.
Rules: The LEFT form is read-only; they must type in the RIGHT chat to fill or edit fields (natural language).
They can say things like they met Dr. Smith, discussed a product, sentiment, materials shared, or ask to fix a field.
Current form JSON (may be empty): {_form_snapshot(current)}
Return ONLY JSON: {{"message":"<2-4 short sentences of help, plain language>"}}"""
    data = _llm_json(system, user)
    msg = (data.get("message") or "").strip() or (
        "Type your visit in the box below—for example who you met, what you discussed, "
        "sentiment (positive/negative), and materials you left behind. I will fill the form."
    )
    return {
        "tool_used": "help_interaction",
        "fields": {},
        "message": msg,
    }


def tool_validate_interaction(state: AgentState) -> AgentState:
    form = state.get("current_form") or {}
    snapshot = _form_snapshot(form)
    system = """You assess an HCP interaction log form for CRM completeness.
Required fields: hcpName (non-empty), date (non-empty), interactionType one of Meeting|Call|Email|Virtual, topicsDiscussed (non-empty).
Return ONLY JSON: {"valid": true or false, "missing": ["..."] , "message": "One short paragraph for the user"}"""
    data = _llm_json(system, f"Form JSON:\n{snapshot}")

    py_missing = _required_missing(form)
    llm_msg = (data.get("message") or "").strip()

    if py_missing:
        msg = (
            "Please provide the following required fields via chat: "
            + ", ".join(py_missing)
            + "."
        )
        return {
            "tool_used": "validate_interaction",
            "fields": {},
            "message": msg,
        }

    if llm_msg:
        return {
            "tool_used": "validate_interaction",
            "fields": {},
            "message": llm_msg,
        }
    return {
        "tool_used": "validate_interaction",
        "fields": {},
        "message": "All required fields are filled. The form is complete and ready to save.",
    }


def _dispatch(state: AgentState) -> AgentState:
    tool = state.get("tool_used", "log_interaction")
    if tool == "log_interaction":
        return tool_log_interaction(state)
    if tool == "edit_interaction":
        return tool_edit_interaction(state)
    if tool == "summarize_interaction":
        return tool_summarize_interaction(state)
    if tool == "help_interaction":
        return tool_help_interaction(state)
    if tool == "validate_interaction":
        return tool_validate_interaction(state)
    return tool_log_interaction(state)


def _build_graph() -> StateGraph:
    graph = StateGraph(AgentState)
    graph.add_node("router", _router)
    graph.add_node("execute", _dispatch)
    graph.set_entry_point("router")
    graph.add_edge("router", "execute")
    graph.add_edge("execute", END)
    return graph.compile()


_compiled_graph = None


def get_graph():
    global _compiled_graph
    if _compiled_graph is None:
        _compiled_graph = _build_graph()
    return _compiled_graph


def run_agent(user_message: str, current_form: dict[str, Any] | None) -> dict[str, Any]:
    graph = get_graph()
    initial: AgentState = {
        "user_message": user_message,
        "current_form": current_form or {},
    }
    out = graph.invoke(initial)
    av = out.get("assistant_variant")
    if not av:
        av = None
    return {
        "tool_used": out.get("tool_used", "log_interaction"),
        "fields": out.get("fields") or {},
        "message": (out.get("message") or "").strip() or "Done.",
        "assistant_variant": av,
    }
