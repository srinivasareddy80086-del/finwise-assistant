"""Phase 12 — Pydantic request/response models for the /chat endpoint."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    session_id: str = Field(..., min_length=1, max_length=128)


class ChatResponse(BaseModel):
    session_id: str
    intent: str
    answer: str
    routing_latency_ms: float


class HealthResponse(BaseModel):
    status: str
    database_reachable: bool
