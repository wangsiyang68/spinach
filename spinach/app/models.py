from __future__ import annotations
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class DatasetEntry(BaseModel):
    id: str
    prompt: str
    metadata: Dict[str, Any] = {}


class Criterion(BaseModel):
    name: str
    description: str
    weight: float = Field(ge=0.0, le=1.0)


class Rubric(BaseModel):
    task_description: str
    criteria: List[Criterion]
    scoring_guide: str  # describes what 0, 50, 100 look like


class CriterionScore(BaseModel):
    criterion_name: str
    score: int = Field(ge=0, le=100)
    reason: str


class JudgeScore(BaseModel):
    criterion_scores: List[CriterionScore]
    overall_score: int = Field(ge=0, le=100)
    explanation: str


class ScoreResult(BaseModel):
    entry_id: str
    prompt: str
    score: int
    criterion_scores: Dict[str, int]
    explanation: str


class EvalStats(BaseModel):
    total: int
    mean_score: float
    median_score: float
    std_score: float
    min_score: int
    max_score: int
    score_distribution: Dict[str, int]


# API request/response shapes
class ChatRequest(BaseModel):
    message: str


class ChatResponse(BaseModel):
    reply: str
    session_id: str


class FeedbackRequest(BaseModel):
    feedback: str
