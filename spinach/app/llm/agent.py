"""
Conversational agent that gathers dataset context from the user.

Uses the generate_response pattern from 3.1 (multi-turn chat with a system prompt).
"""
from __future__ import annotations
from typing import Dict, List

from app.llm.client import generate_response
from app.models import Rubric

_AGENT_SYSTEM = """\
You are an expert LLM evaluation designer. Your job is to help the user design evaluation \
metrics for their LLM dataset.

You will have a short conversation to understand:
1. What the dataset is about (domain, task type, what the prompts represent)
2. What quality dimensions the user cares about (clarity, relevance, difficulty, etc.)
3. Any specific criteria that matter for their use case

Guidelines:
- Be concise and conversational
- Ask one focused question at a time
- Build on what the user tells you
- After gathering enough context (usually 2–4 exchanges), offer to generate the rubric

Dataset loaded:
- Entries: {num_entries}
- Sample prompts:
{sample_prompts}"""

_REFINE_SYSTEM = """\
You are an expert LLM evaluation designer. The user has reviewed the scored results and \
wants to refine the existing rubric.

Current rubric:
Task: {task_description}
Criteria:
{criteria_text}

Help the user understand what changes to make. Be concise and specific."""


def build_agent_system(num_entries: int, sample_prompts: List[str]) -> str:
    samples = "\n".join(
        f"  [{i+1}] {p[:250]}{'…' if len(p) > 250 else ''}"
        for i, p in enumerate(sample_prompts[:3])
    )
    return _AGENT_SYSTEM.format(num_entries=num_entries, sample_prompts=samples)


def build_refine_system(rubric: Rubric) -> str:
    criteria_text = "\n".join(
        f"  - {c.name} ({c.weight:.0%}): {c.description}"
        for c in rubric.criteria
    )
    return _REFINE_SYSTEM.format(
        task_description=rubric.task_description,
        criteria_text=criteria_text,
    )


def chat(
    model: str,
    history: List[Dict[str, str]],
    system_prompt: str,
) -> str:
    messages = [{"role": "system", "content": system_prompt}] + history

    return generate_response(model=model, messages=messages, temperature=0.7, max_tokens=300)
