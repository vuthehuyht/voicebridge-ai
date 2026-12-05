"""Health Check Response Schema."""

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """Payload for system health and liveness check."""

    status: str
    service: str
    env: str
    checks: dict[str, str] = Field(default_factory=dict)
