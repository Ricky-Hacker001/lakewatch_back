from pydantic import BaseModel
from typing import Optional


class ReportResponse(BaseModel):
    id: str
    photo_url: Optional[str] = None
    latitude: float
    longitude: float
    violation_type: str
    description: Optional[str] = None
    timestamp: str
    status: str
    buffer_zone_flag: int = 0
    upvotes: int = 0
    admin_remarks: Optional[str] = None

    model_config = {"from_attributes": True}


class StatusUpdate(BaseModel):
    status: str


class RemarksUpdate(BaseModel):
    admin_remarks: Optional[str] = None


class LoginRequest(BaseModel):
    username: str
    password: str


class LakeResponse(BaseModel):
    id: str
    name: str
    boundary_polygon: str
    buffer_polygon: str
    buffer_zone_meters: int

    model_config = {"from_attributes": True}
