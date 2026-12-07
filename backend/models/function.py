from __future__ import annotations

import time
from sqlalchemy import Boolean, Column, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from backend.db.database import Base


class Function(Base):
    """Metadata and configuration for a deployed serverless function."""

    __tablename__ = "functions"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, index=True, nullable=False)
    route = Column(String, unique=True, index=True, nullable=False)
    language = Column(String, nullable=False)  # python | javascript
    code = Column(Text, nullable=False)
    timeout = Column(Integer, default=30, nullable=False)
    memory_limit_mb = Column(Integer, default=128, nullable=False)
    cpu_quota = Column(Float, default=0.5, nullable=False)
    network_enabled = Column(Boolean, default=False, nullable=False)
    env_vars = Column(Text, default="{}", nullable=False)
    container_image = Column(String, nullable=True)
    gvisor_image = Column(String, nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    virtualization = Column(String, default="process", nullable=False)  # process | docker | gvisor
    version = Column(Integer, default=1, nullable=False)
    build_status = Column(String, default="ready", nullable=False)  # ready | failed | pending
    build_log = Column(Text, default="", nullable=False)
    created_at = Column(Float, default=time.time, nullable=False)
    updated_at = Column(Float, default=time.time, nullable=False)

    executions = relationship(
        "Execution", back_populates="function", cascade="all, delete-orphan"
    )
    benchmarks = relationship(
        "BenchmarkRun", back_populates="function", cascade="all, delete-orphan"
    )


class Execution(Base):
    """Per-invocation telemetry, stdout/stderr, and cold/warm breakdown."""

    __tablename__ = "executions"

    id = Column(Integer, primary_key=True, index=True)
    function_id = Column(Integer, ForeignKey("functions.id", ondelete="CASCADE"), nullable=False, index=True)
    version = Column(Integer, default=1, nullable=False)
    start_time = Column(Float, nullable=False, index=True)
    end_time = Column(Float, nullable=False)
    execution_time = Column(Float, nullable=False)  # total ms
    init_time_ms = Column(Float, default=0.0, nullable=False)
    exec_duration_ms = Column(Float, default=0.0, nullable=False)
    is_cold_start = Column(Boolean, default=False, nullable=False)
    status = Column(String, nullable=False)  # success | error | timeout
    stdout = Column(Text, default="", nullable=False)
    stderr = Column(Text, default="", nullable=False)
    error_message = Column(Text, nullable=True)
    memory_peak_mb = Column(Float, nullable=True)
    virtualization = Column(String, nullable=False)
    request_payload = Column(Text, nullable=True)
    response_payload = Column(Text, nullable=True)

    function = relationship("Function", back_populates="executions")


class BenchmarkRun(Base):
    """Persisted multi-runtime benchmark report for a function."""

    __tablename__ = "benchmark_runs"

    id = Column(Integer, primary_key=True, index=True)
    function_id = Column(Integer, ForeignKey("functions.id", ondelete="CASCADE"), nullable=False, index=True)
    iterations = Column(Integer, nullable=False)
    results_json = Column(Text, nullable=False)
    created_at = Column(Float, default=time.time, nullable=False)

    function = relationship("Function", back_populates="benchmarks")
