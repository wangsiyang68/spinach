"""
Judge LLM pipeline.

For each dataset entry, asks a Judge LLM to score it 0–100 across all rubric
criteria, then returns ranked ScoreResult objects.

Uses generate_structured_responses_parallel from 3.2 (ThreadPoolExecutor).
"""
from __future__ import annotations
from typing import List

from app.config import JUDGE_MODEL, MAX_JUDGE_WORKERS
from app.llm.client import generate_structured_responses_parallel
from app.models import DatasetEntry, JudgeScore, Rubric, ScoreResult

_JUDGE_SYSTEM = """\
You are an expert evaluator. Score the given prompt according to the rubric below.

Task being evaluated: {task_description}

Criteria (weight → description):
{criteria_text}

Scoring guide:
{scoring_guide}

Additional context fields (e.g. label, category) may be provided alongside the prompt — \
use them to inform your scoring where relevant.

For each criterion give a score 0–100 and a concise reason.
Then compute a weighted overall_score (sum of criterion_score × weight, rounded to int).
Keep explanations brief (1–2 sentences each)."""


def _build_system(rubric: Rubric) -> str:
    criteria_text = "\n".join(
        f"  {c.weight:.0%}  {c.name}: {c.description}" for c in rubric.criteria
    )
    return _JUDGE_SYSTEM.format(
        task_description=rubric.task_description,
        criteria_text=criteria_text,
        scoring_guide=rubric.scoring_guide,
    )


def _build_messages(system: str, entry: DatasetEntry) -> List[dict]:
    user_content = f"Evaluate this prompt:\n\n{entry.prompt}"
    if entry.metadata:
        meta_lines = "\n".join(f"  {k}: {v}" for k, v in entry.metadata.items())
        user_content += f"\n\nAdditional context from dataset:\n{meta_lines}"
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user_content},
    ]


def judge_dataset(
    rubric: Rubric,
    entries: List[DatasetEntry],
    model: str = JUDGE_MODEL,
    max_workers: int = MAX_JUDGE_WORKERS,
) -> List[ScoreResult]:
    system = _build_system(rubric)
    messages_list = [_build_messages(system, e) for e in entries]

    raw_scores: List[JudgeScore] = generate_structured_responses_parallel(
        model=model,
        messages_list=messages_list,
        response_format=JudgeScore,
        temperature=0.3,
        max_tokens=800,
        max_workers=max_workers,
    )

    results = []
    for entry, raw in zip(entries, raw_scores):
        criterion_scores = {cs.criterion_name: cs.score for cs in raw.criterion_scores}
        results.append(ScoreResult(
            entry_id=entry.id,
            prompt=entry.prompt,
            score=raw.overall_score,
            criterion_scores=criterion_scores,
            explanation=raw.explanation,
        ))
    return results
