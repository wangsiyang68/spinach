"""
Dataset ingestion — supports CSV and JSONL/JSON-array files.

Auto-detects the prompt column by checking common column names.
Returns a list of DatasetEntry objects for use by the rest of the pipeline.
"""
from __future__ import annotations
import io
import json
import uuid
from typing import Dict, List, Optional, Tuple

import pandas as pd

from app.models import DatasetEntry

_COMMON_PROMPT_COLS = ["prompt", "question", "text", "input", "query", "message", "content"]


def _detect_col(columns: List[str]) -> Optional[str]:
    cols_lower = {c.lower(): c for c in columns}
    for candidate in _COMMON_PROMPT_COLS:
        if candidate in cols_lower:
            return cols_lower[candidate]
    # Fall back to first column
    return columns[0] if columns else None


def _rows_to_entries(records: List[Dict], col: str) -> List[DatasetEntry]:
    entries = []
    for record in records:
        meta = {k: v for k, v in record.items() if k != col}
        entries.append(DatasetEntry(
            id=str(uuid.uuid4()),
            prompt=str(record.get(col, "")),
            metadata=meta,
        ))
    return entries


def _load_csv(content: bytes, prompt_col: Optional[str]) -> Tuple[List[DatasetEntry], str]:
    df = pd.read_csv(io.BytesIO(content))
    col = prompt_col or _detect_col(list(df.columns))
    if col is None or col not in df.columns:
        raise ValueError(
            f"Could not find prompt column. Available: {list(df.columns)}"
        )
    records = df.to_dict(orient="records")
    return _rows_to_entries(records, col), col


def _load_jsonl(content: bytes, prompt_col: Optional[str]) -> Tuple[List[DatasetEntry], str]:
    text = content.decode("utf-8").strip()
    # Handle both JSON arrays and newline-delimited JSON
    if text.startswith("["):
        records = json.loads(text)
    else:
        records = [json.loads(line) for line in text.splitlines() if line.strip()]

    if not records:
        raise ValueError("File is empty or has no valid records.")

    col = prompt_col or _detect_col(list(records[0].keys()))
    if col is None:
        raise ValueError("Could not detect a prompt column in the JSON file.")
    return _rows_to_entries(records, col), col


def load_dataset(
    content: bytes,
    filename: str,
    prompt_col: Optional[str] = None,
) -> Tuple[List[DatasetEntry], str]:
    """
    Load a dataset file and return (entries, detected_column_name).

    Supported formats: .csv, .jsonl, .json
    """
    fname = filename.lower()
    if fname.endswith(".csv"):
        return _load_csv(content, prompt_col)
    if fname.endswith((".jsonl", ".json")):
        return _load_jsonl(content, prompt_col)
    raise ValueError(f"Unsupported format '{filename}'. Use .csv or .jsonl")
