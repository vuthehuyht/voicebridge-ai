"""Health Check Response Schema."""

from pydantic import BaseModel, ConfigDict, Field


class HealthResponse(BaseModel):
    """Payload for system health and liveness check."""

    model_config = ConfigDict(populate_by_name=True)

    status: str
    service: str
    env: str
    checks: dict[str, str] = Field(default_factory=dict)
    latencies_ms: dict[str, float] = Field(default_factory=dict, serialization_alias="latenciesMs")
