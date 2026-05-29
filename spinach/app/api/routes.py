"""
FastAPI routes.

POST /api/sessions                        – upload dataset, create session
GET  /api/sessions/{id}                   – session info
POST /api/sessions/{id}/chat              – send message to agent
POST /api/sessions/{id}/rubric/generate   – synthesize rubric from conversation
PUT  /api/sessions/{id}/rubric            – save/overwrite rubric (user edits)
GET  /api/sessions/{id}/rubric            – fetch latest rubric
POST /api/sessions/{id}/evaluate          – run judge pipeline
GET  /api/sessions/{id}/results           – top/bottom 10 + stats
POST /api/sessions/{id}/feedback          – refine rubric via feedback chat
"""
from __future__ import annotations
import asyncio
import statistics
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app import config
from app.ingestion.loader import load_dataset
from app.llm.agent import build_agent_system, build_refine_system, chat
from app.llm.judge import judge_dataset
from app.llm.metric_synthesis import refine_rubric, synthesize_rubric
from app.models import ChatRequest, EvalStats, FeedbackRequest, Rubric
from app.storage import db

router = APIRouter(prefix="/api")


# ── Session ────────────────────────────────────────────────────────────────────

@router.post("/sessions")
async def create_session(
    file: UploadFile = File(...),
    prompt_column: Optional[str] = Form(None),
):
    content = await file.read()
    try:
        entries, detected_col = load_dataset(content, file.filename or "dataset", prompt_column)
    except Exception as exc:
        raise HTTPException(400, str(exc))

    session_id = db.create_session(file.filename or "dataset")
    db.save_entries(session_id, entries)

    return {
        "session_id": session_id,
        "dataset_name": file.filename,
        "entries_count": len(entries),
        "detected_column": detected_col,
        "preview": [e.prompt[:300] for e in entries[:3]],
    }


@router.get("/sessions/{session_id}")
async def get_session(session_id: str):
    session = db.get_session(session_id)
    if not session:
        raise HTTPException(404, "Session not found")
    return session


# ── Conversation ───────────────────────────────────────────────────────────────

@router.post("/sessions/{session_id}/chat")
async def chat_endpoint(session_id: str, req: ChatRequest):
    session = db.get_session(session_id)
    if not session:
        raise HTTPException(404, "Session not found")

    entries = db.get_entries(session_id)
    system = build_agent_system(
        num_entries=len(entries),
        sample_prompts=[e.prompt for e in entries[:3]],
    )

    db.add_message(session_id, "user", req.message)
    history = db.get_history(session_id)

    reply = await asyncio.to_thread(chat, config.AGENT_MODEL, history, system)
    db.add_message(session_id, "assistant", reply)

    return {"reply": reply, "session_id": session_id}


# ── Rubric ─────────────────────────────────────────────────────────────────────

@router.post("/sessions/{session_id}/rubric/generate")
async def generate_rubric_endpoint(session_id: str):
    if not db.get_session(session_id):
        raise HTTPException(404, "Session not found")

    history = db.get_history(session_id)
    if not history:
        raise HTTPException(400, "No conversation history. Chat with the agent first.")

    rubric = await asyncio.to_thread(synthesize_rubric, config.AGENT_MODEL, history)
    rubric_id = db.save_rubric(session_id, rubric)
    db.update_status(session_id, "rubric_ready")

    return {"rubric_id": rubric_id, "rubric": rubric.model_dump()}


@router.put("/sessions/{session_id}/rubric")
async def update_rubric(session_id: str, rubric: Rubric):
    if not db.get_session(session_id):
        raise HTTPException(404, "Session not found")
    rubric_id = db.save_rubric(session_id, rubric)
    return {"rubric_id": rubric_id, "rubric": rubric.model_dump()}


@router.get("/sessions/{session_id}/rubric")
async def get_rubric(session_id: str):
    if not db.get_session(session_id):
        raise HTTPException(404, "Session not found")
    result = db.get_latest_rubric(session_id)
    if not result:
        raise HTTPException(404, "No rubric yet")
    rubric_id, rubric = result
    return {"rubric_id": rubric_id, "rubric": rubric.model_dump()}


# ── Evaluation ─────────────────────────────────────────────────────────────────

@router.post("/sessions/{session_id}/evaluate")
async def evaluate(session_id: str):
    if not db.get_session(session_id):
        raise HTTPException(404, "Session not found")

    result = db.get_latest_rubric(session_id)
    if not result:
        raise HTTPException(400, "Generate a rubric first.")
    rubric_id, rubric = result

    entries = db.get_entries(session_id)
    if not entries:
        raise HTTPException(400, "No dataset entries found.")

    db.update_status(session_id, "evaluating")
    try:
        score_results = await asyncio.to_thread(judge_dataset, rubric, entries)
    except Exception as exc:
        db.update_status(session_id, "rubric_ready")
        raise HTTPException(500, f"Evaluation failed: {exc}")

    db.save_results(session_id, rubric_id, score_results)
    db.update_status(session_id, "done")

    return {"run_id": rubric_id, "entries_scored": len(score_results)}


# ── Results ────────────────────────────────────────────────────────────────────

@router.get("/sessions/{session_id}/results")
async def get_results(session_id: str):
    if not db.get_session(session_id):
        raise HTTPException(404, "Session not found")

    run_id = db.get_latest_run_id(session_id)
    if not run_id:
        raise HTTPException(404, "No evaluation results yet.")

    all_results = db.get_results(session_id, run_id)
    if not all_results:
        raise HTTPException(404, "No results found.")

    scores = [r.score for r in all_results]
    sorted_desc = sorted(all_results, key=lambda r: r.score, reverse=True)

    # 10-point buckets — use "100–100" so all keys are non-integer strings,
    # preventing JS from hoisting "100" to the front of Object.keys()
    distribution: dict = {f"{i*10}–{i*10+9}": 0 for i in range(10)}
    distribution["100–100"] = 0
    for s in scores:
        if s >= 100:
            distribution["100–100"] += 1
        else:
            bucket = f"{(s // 10) * 10}–{(s // 10) * 10 + 9}"
            distribution[bucket] += 1

    stats = EvalStats(
        total=len(scores),
        mean_score=round(statistics.mean(scores), 1),
        median_score=round(statistics.median(scores), 1),
        std_score=round(statistics.stdev(scores) if len(scores) > 1 else 0.0, 1),
        min_score=min(scores),
        max_score=max(scores),
        score_distribution=distribution,
    )

    return {
        "session_id": session_id,
        "run_id": run_id,
        "top_10": [r.model_dump() for r in sorted_desc[:10]],
        "bottom_10": [r.model_dump() for r in sorted_desc[-10:][::-1]],
        "all_results": [r.model_dump() for r in sorted_desc],
        "stats": stats.model_dump(),
    }


# ── Feedback ───────────────────────────────────────────────────────────────────

@router.post("/sessions/{session_id}/feedback")
async def feedback_endpoint(session_id: str, req: FeedbackRequest):
    if not db.get_session(session_id):
        raise HTTPException(404, "Session not found")

    result = db.get_latest_rubric(session_id)
    if not result:
        raise HTTPException(400, "No rubric to refine.")
    _, current_rubric = result

    system = build_refine_system(current_rubric)
    db.add_message(session_id, "user", req.feedback, context="feedback")
    history = db.get_history(session_id, context="feedback")

    reply = await asyncio.to_thread(chat, config.AGENT_MODEL, history, system)
    db.add_message(session_id, "assistant", reply, context="feedback")

    refined = await asyncio.to_thread(refine_rubric, config.AGENT_MODEL, current_rubric, history)
    rubric_id = db.save_rubric(session_id, refined)

    return {
        "reply": reply,
        "rubric": refined.model_dump(),
        "rubric_id": rubric_id,
    }
