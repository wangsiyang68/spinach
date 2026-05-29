"""
Rubric generation and refinement.

Takes the conversation history and produces a structured Rubric via
generate_structured_response (instructor-backed, from 3.2 pattern).
"""
from __future__ import annotations
from typing import Dict, List

from app.llm.client import generate_structured_response
from app.models import Rubric

_SYNTHESIS_SYSTEM = """\
You are an expert LLM evaluation designer. Based on the conversation provided, generate \
a structured evaluation rubric.

Rules:
- task_description: 1–2 sentences on what the dataset is testing
- criteria: 3–5 items; weights must sum to exactly 1.0; each criterion must be concrete \
  and measurable (not vague like "quality")
- scoring_guide: describe what a score of 0, 50, and 100 looks like overall"""

_SYNTHESIS_USER = """\
Conversation:
{conversation}

Generate a rubric with 3–5 criteria directly relevant to what was discussed."""

_REFINE_SYSTEM = """\
You are an expert LLM evaluation designer refining an existing rubric based on user feedback.

Current rubric:
Task: {task_description}
Criteria:
{criteria_text}

Generate an improved rubric that addresses the feedback. Keep weights summing to 1.0."""

_REFINE_USER = """\
Feedback conversation:
{conversation}

Produce the updated rubric."""


def synthesize_rubric(model: str, history: List[Dict[str, str]]) -> Rubric:
    conversation = "\n".join(f"{m['role'].upper()}: {m['content']}" for m in history)
    messages = [
        {"role": "system", "content": _SYNTHESIS_SYSTEM},
        {"role": "user", "content": _SYNTHESIS_USER.format(conversation=conversation)},
    ]
    return generate_structured_response(
        model=model, messages=messages, response_format=Rubric, temperature=0.3
    )


def refine_rubric(
    model: str,
    current: Rubric,
    feedback_history: List[Dict[str, str]],
) -> Rubric:
    criteria_text = "\n".join(
        f"  - {c.name} ({c.weight:.0%}): {c.description}" for c in current.criteria
    )
    conversation = "\n".join(
        f"{m['role'].upper()}: {m['content']}" for m in feedback_history
    )
    messages = [
        {"role": "system", "content": _REFINE_SYSTEM.format(
            task_description=current.task_description,
            criteria_text=criteria_text,
        )},
        {"role": "user", "content": _REFINE_USER.format(conversation=conversation)},
    ]
    return generate_structured_response(
        model=model, messages=messages, response_format=Rubric, temperature=0.3
    )
