import datetime as dt
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field

# Use dt.date / dt.time in response models so field names `date` / `time` never shadow types.


class FormStateCamel(BaseModel):
    """Current form from frontend (camelCase)."""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    hcpName: str = ""
    interactionType: str = "Meeting"
    date: str = ""
    time: str = ""
    attendees: str = ""
    topicsDiscussed: str = ""
    materialsShared: str = ""
    sentiment: str = ""
    summary: str = ""
    outcomes: str = ""
    followUpActions: str = ""


class ChatRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    message: str = Field(..., min_length=1, max_length=50000)
    currentForm: Optional[FormStateCamel] = None


class ChatResponse(BaseModel):
    tool_used: str
    fields: dict[str, Any] = Field(default_factory=dict)
    message: str
    # When "success", log_interaction populated the form — chat UI uses green styling.
    assistant_variant: Optional[str] = None


class InteractionCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    hcpName: str
    interactionType: str
    date: str
    time: str = ""
    attendees: str = ""
    topicsDiscussed: str
    materialsShared: str = ""
    sentiment: str = ""
    summary: str = ""
    outcomes: str = ""
    followUpActions: str = ""


class InteractionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    hcp_name: str
    interaction_type: str
    date: dt.date
    time: Optional[dt.time] = None
    attendees: Optional[str] = None
    topics_discussed: str
    materials_shared: Optional[str] = None
    sentiment: Optional[str] = None
    summary: Optional[str] = None
    follow_up_date: Optional[dt.date] = None
    follow_up_notes: Optional[str] = None
    created_at: Optional[str] = None
