"""Unit tests for HealthResponse schema."""

from app.schemas.responses.health import HealthResponse


def test_health_response_defaults_and_alias_serialization() -> None:
    minimal = HealthResponse(status="ok", service="voicebridgeai-backend", env="local")
    assert minimal.checks == {}
    assert minimal.latencies_ms == {}
    assert minimal.model_dump(by_alias=True)["latenciesMs"] == {}

    by_field = HealthResponse(
        status="ok",
        service="voicebridgeai-backend",
        env="dev",
        checks={"database": "ok", "redis": "ok"},
        latencies_ms={"database": 1.25, "redis": 0.45},
    )
    assert by_field.model_dump(by_alias=True)["latenciesMs"] == {
        "database": 1.25,
        "redis": 0.45,
    }

    by_field_dict = HealthResponse.model_validate(
        {
            "status": "degraded",
            "service": "voicebridgeai-backend",
            "env": "production",
            "checks": {"database": "ok", "redis": "error"},
            "latencies_ms": {"database": 2.1, "redis": 2000.0},
        }
    )
    assert by_field_dict.latencies_ms == {"database": 2.1, "redis": 2000.0}
    assert by_field_dict.model_dump(by_alias=True)["latenciesMs"] == {
        "database": 2.1,
        "redis": 2000.0,
    }
