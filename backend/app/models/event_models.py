from pydantic import BaseModel, Field
from typing import Optional, Literal

class EventIn(BaseModel):
    type: Literal["presence", "audio", "device", "visitor", "activity"]
    zone: str
    ts: Optional[float] = None
    role: Optional[Literal["caregiver", "dependent", "unknown"]] = None
    verified: bool = False
    present: Optional[bool] = None
    quality_ok: bool = True
    confidence: Optional[float] = Field(None, ge=0, le=1)
    category: Optional[str] = None
    duration: Optional[float] = None
    device: Optional[Literal["camera", "microphone"]] = None
    available: Optional[bool] = None
    track_id: Optional[str] = None
    state: Optional[str] = None
    model_version: Optional[str] = None

class RoleAssign(BaseModel):
    zone: str
    track_id: str
    role: Literal["caregiver", "dependent", "unknown"]

class ExpectedVisitor(BaseModel):
    name: str
    start_ts: float
    end_ts: float
