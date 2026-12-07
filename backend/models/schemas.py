from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

ROUTE_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")


class FunctionBase(BaseModel):
    name: str = Field(..., min_length=2, max_length=64)
    route: str = Field(..., min_length=1, max_length=64)
    language: str = Field(..., description="python or javascript")
    code: str = Field(..., min_length=1)
    timeout: int = Field(default=30, ge=1, le=300)
    memory_limit_mb: int = Field(default=128, ge=32, le=2048)
    cpu_quota: float = Field(default=0.5, ge=0.1, le=4.0)
    network_enabled: bool = False
    env_vars: Dict[str, str] = Field(default_factory=dict)
    virtualization: str = Field(default="process")

    @field_validator("route")
    @classmethod
    def validate_route(cls, v: str) -> str:
        cleaned = v.strip().lstrip("/")
        if not ROUTE_PATTERN.match(cleaned):
            raise ValueError("Route must contain only letters, numbers, hyphens, or underscores")
        return cleaned

    @field_validator("language")
    @classmethod
    def validate_language(cls, v: str) -> str:
        lang = v.strip().lower()
        if lang not in ("python", "javascript"):
            raise ValueError("Language must be 'python' or 'javascript'")
        return lang

    @field_validator("virtualization")
    @classmethod
    def validate_virtualization(cls, v: str) -> str:
        rt = v.strip().lower()
        if rt in ("runsc", "gvisor"):
            return "gvisor"
        if rt in ("docker", "runc"):
            return "docker"
        if rt in ("process", "sandbox", "local"):
            return "process"
        raise ValueError("Virtualization must be 'process', 'docker', or 'gvisor'")


class FunctionCreate(FunctionBase):
    pass


class FunctionUpdate(FunctionBase):
    is_active: Optional[bool] = None


class FunctionSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    route: str
    language: str
    code: str
    timeout: int
    memory_limit_mb: int
    cpu_quota: float
    network_enabled: bool
    env_vars: Dict[str, str] = Field(default_factory=dict)
    container_image: Optional[str] = None
    gvisor_image: Optional[str] = None
    is_active: bool
    virtualization: str
    version: int
    build_status: str
    build_log: str = ""
    created_at: float
    updated_at: float
    execution_count: int = 0
    avg_latency_ms: float = 0.0
    success_rate: float = 0.0

    @field_validator("env_vars", mode="before")
    @classmethod
    def parse_env_vars(cls, v: Any) -> Dict[str, str]:
        if isinstance(v, dict):
            return {str(k): str(val) for k, val in v.items()}
        if isinstance(v, str):
            try:
                parsed = json.loads(v)
                if isinstance(parsed, dict):
                    return {str(k): str(val) for k, val in parsed.items()}
            except Exception:
                pass
        return {}


class ExecutionSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    function_id: int
    function_name: Optional[str] = None
    version: int
    start_time: float
    end_time: float
    execution_time: float
    init_time_ms: float
    exec_duration_ms: float
    is_cold_start: bool
    status: str
    stdout: str = ""
    stderr: str = ""
    error_message: Optional[str] = None
    memory_peak_mb: Optional[float] = None
    virtualization: str
    request_payload: Optional[str] = None
    response_payload: Optional[str] = None


class BenchmarkRunSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    function_id: int
    iterations: int
    results: Dict[str, Any]
    created_at: float


class FunctionWithExecutions(FunctionSchema):
    executions: List[ExecutionSchema] = Field(default_factory=list)
    benchmarks: List[BenchmarkRunSchema] = Field(default_factory=list)


class BenchmarkRequest(BaseModel):
    payload: Dict[str, Any] = Field(default_factory=dict)
    iterations: int = Field(default=5, ge=2, le=50)
    runtimes: Optional[List[str]] = None
