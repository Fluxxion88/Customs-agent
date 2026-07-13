"""RAG embeddings module — batch computation of embeddings for corrections.

Uses OpenAI text-embedding-3-small (1536-dimensional vectors).
Specifically: for each corrections record with embedding_status='pending'
and a non-empty item_name — it computes an embedding of the item_name field and stores it
in the DB with embedding_status='synced'. On an OpenAI/network error — it marks 'failed'.

See also:
- pipeline_runner.py (B.3 will use these embeddings for retrieval)
- app.py endpoints /api/rag/sync, /api/rag/status
"""

from __future__ import annotations

import os
import logging
from typing import Any

from openai import OpenAI
from sqlalchemy.orm import Session

from models import Correction

logger = logging.getLogger(__name__)

EMBEDDING_MODEL = "text-embedding-3-small"
EMBEDDING_DIM = 1536
DEFAULT_BATCH_SIZE = 100


def _get_client() -> OpenAI:
    """Lazy initialization of the OpenAI client. Fails with a clear message if the key is missing."""
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set — RAG sync cannot proceed")
    return OpenAI(api_key=api_key)


def _normalize_text(text: str | None) -> str:
    """Normalize item_name into a form suitable for embedding. Trim, truncate to 2000 chars (OpenAI limit is 8192 tokens, we leave a margin)."""
    if not text:
        return ""
    return text.strip()[:2000]


def embed_pending(
    session: Session,
    batch_size: int = DEFAULT_BATCH_SIZE,
    limit: int | None = None,
) -> dict[str, int]:
    """Compute embeddings for all corrections with embedding_status='pending'.

    Args:
        session: SQLAlchemy session
        batch_size: OpenAI batch size (max 100, API limit 2048)
        limit: total limit of edits to process (None = all)

    Returns:
        dict: {processed, succeeded, failed, skipped}
    """
    query = (
        session.query(Correction)
        .filter(Correction.embedding_status == "pending")
        .filter(Correction.item_name.isnot(None))
        .order_by(Correction.id.asc())
    )
    if limit is not None:
        query = query.limit(limit)

    pending = query.all()

    counters = {"processed": 0, "succeeded": 0, "failed": 0, "skipped": 0}

    if not pending:
        return counters

    client = _get_client()

    # Batches of batch_size
    for batch_start in range(0, len(pending), batch_size):
        batch = pending[batch_start : batch_start + batch_size]
        texts = []
        valid_rows = []

        for row in batch:
            normalized = _normalize_text(row.item_name)
            if not normalized:
                row.embedding_status = "skipped"
                counters["skipped"] += 1
                counters["processed"] += 1
                continue
            texts.append(normalized)
            valid_rows.append(row)

        if not texts:
            continue

        try:
            response = client.embeddings.create(
                model=EMBEDDING_MODEL,
                input=texts,
            )
        except Exception as e:
            # On a whole-batch error — mark all valid rows of this batch as failed
            logger.exception("OpenAI embeddings call failed for batch starting at %d: %s", batch_start, e)
            for row in valid_rows:
                row.embedding_status = "failed"
                counters["failed"] += 1
                counters["processed"] += 1
            session.commit()
            continue

        # Distribute the results back
        if len(response.data) != len(valid_rows):
            logger.error("OpenAI returned %d embeddings for %d inputs — mismatch, marking batch as failed",
                         len(response.data), len(valid_rows))
            for row in valid_rows:
                row.embedding_status = "failed"
                counters["failed"] += 1
                counters["processed"] += 1
            session.commit()
            continue

        for row, item in zip(valid_rows, response.data):
            row.embedding = item.embedding
            row.embedding_status = "synced"
            counters["succeeded"] += 1
            counters["processed"] += 1

        session.commit()

    return counters


def status_counts(session: Session) -> dict[str, int]:
    """Return counts by embedding_status. For GET /api/rag/status."""
    from sqlalchemy import func

    rows = (
        session.query(Correction.embedding_status, func.count(Correction.id))
        .group_by(Correction.embedding_status)
        .all()
    )

    counts = {"total": 0, "pending": 0, "synced": 0, "superseded": 0, "failed": 0, "skipped": 0}
    for status, n in rows:
        counts[status] = int(n)
        counts["total"] += int(n)
    return counts


# ─── RAG retrieval (B.3) ──────────────────────────────────────────────


DEFAULT_RAG_K = 3
DEFAULT_RAG_MAX_DISTANCE = 0.4


def is_rag_enabled() -> bool:
    """Feature flag for RAG blending. Default: false (safe rollout)."""
    return os.environ.get("RAG_ENABLED", "false").lower() in ("true", "1", "yes")


def _build_query_text(item: dict) -> str:
    """Build the query text for embedding from the item dict (Phase 3/4 format).

    Uses the same fields as item_name in corrections (B.1), for semantic symmetry.
    """
    parts = []
    for key in ("type", "brand", "name_ru"):
        val = item.get(key)
        if val:
            parts.append(str(val).strip())
    text = " ".join(parts).strip()
    # Fall back to name_en if name_ru is empty
    if not text:
        parts = []
        for key in ("type", "brand", "name_en"):
            val = item.get(key)
            if val:
                parts.append(str(val).strip())
        text = " ".join(parts).strip()
    return text[:2000]


def embed_queries(texts: list[str]) -> list[list[float] | None]:
    """Batch embedding for retrieval queries. One OpenAI call for all queries.

    Returns:
        list parallel to texts; None if the embedding could not be obtained (a general error → all None).
    """
    valid_indices = [i for i, t in enumerate(texts) if t and t.strip()]
    if not valid_indices:
        return [None] * len(texts)

    valid_texts = [texts[i] for i in valid_indices]

    try:
        client = _get_client()
        response = client.embeddings.create(
            model=EMBEDDING_MODEL,
            input=valid_texts,
        )
    except Exception as e:
        logger.warning("[RAG] batch query embedding failed: %s", e)
        return [None] * len(texts)

    if len(response.data) != len(valid_texts):
        logger.warning("[RAG] OpenAI returned %d embeddings for %d inputs — mismatch",
                       len(response.data), len(valid_texts))
        return [None] * len(texts)

    result: list[list[float] | None] = [None] * len(texts)
    for valid_i, item in zip(valid_indices, response.data):
        result[valid_i] = list(item.embedding)
    return result


def find_neighbors_for_embedding(
    session,
    query_embedding: list[float],
    k: int = DEFAULT_RAG_K,
    max_distance: float = DEFAULT_RAG_MAX_DISTANCE,
) -> list[dict]:
    """Find the top-k expert edits closest by cosine distance to query_embedding.

    Filters:
        - embedding_status = 'synced' (has a vector, not superseded)
        - was_changed = true (a real edit, not a click/reset)
        - igor_code IS NOT NULL
        - cosine_distance < max_distance

    Returns:
        list of dicts: [{item_name, igor_code, material, distance}], sorted by distance asc.
        material is pulled via a LEFT JOIN on items by item_id (phase3_data->>'material');
        NULL-safe (no item_id / no phase3_data / no key → "").
    """
    if not query_embedding:
        return []

    from sqlalchemy import text as _sql_text

    # pgvector cosine distance operator: <=>
    # Returns values 0..2 (0=identical, 2=opposite)
    # LEFT JOIN on items — only to display the neighbor's material (read-only, no migrations).
    # Filters/ORDER BY/LIMIT are unchanged.
    sql = _sql_text("""
        SELECT
            c.item_name AS item_name,
            c.igor_code AS igor_code,
            i.phase3_data ->> 'material' AS material,
            c.embedding <=> CAST(:qemb AS vector) AS distance
        FROM corrections c
        LEFT JOIN items i ON c.item_id = i.id
        WHERE c.embedding_status = 'synced'
          AND c.was_changed = true
          AND c.igor_code IS NOT NULL
          AND c.embedding IS NOT NULL
          AND c.embedding <=> CAST(:qemb AS vector) < :max_dist
        ORDER BY c.embedding <=> CAST(:qemb AS vector)
        LIMIT :k
    """)

    # pgvector expects a string of the form '[0.1,0.2,...]'
    qemb_str = "[" + ",".join(repr(float(x)) for x in query_embedding) + "]"

    rows = session.execute(
        sql,
        {"qemb": qemb_str, "max_dist": max_distance, "k": k},
    ).fetchall()

    return [
        {
            "item_name": str(row.item_name) if row.item_name else "",
            "igor_code": str(row.igor_code) if row.igor_code else "",
            "material": str(row.material) if row.material else "",
            "distance": float(row.distance),
        }
        for row in rows
    ]


def build_rag_context_for_items(
    items: list[dict],
    k: int = DEFAULT_RAG_K,
    max_distance: float = DEFAULT_RAG_MAX_DISTANCE,
) -> str:
    """Build the RAG block to blend into the user_prompt.

    Makes one batch embedding call for all items, then for each item searches for neighbors in the DB.
    If no neighbors are found for any item — returns "".

    Returns:
        A formatted text block (or "" if there are no neighbors / RAG is disabled / an error).
    """
    if not items:
        return ""

    # 1. Prepare query texts
    queries = [_build_query_text(item) for item in items]

    # 2. Batch embedding
    embeddings = embed_queries(queries)
    if all(e is None for e in embeddings):
        print("[RAG] all query embeddings failed — skipping RAG for this batch")
        return ""

    # 3. Search for neighbors for each item in a single session
    from database import SessionLocal

    blocks = []
    found_any = False
    with SessionLocal() as session:
        for i, (item, qemb) in enumerate(zip(items, embeddings)):
            idx = item.get("idx", "?")
            if qemb is None:
                print(f"[RAG] idx={idx}: query embedding skipped (empty text)")
                continue
            neighbors = find_neighbors_for_embedding(session, qemb, k=k, max_distance=max_distance)
            if neighbors:
                found_any = True
                distances_str = ", ".join(f"{n['distance']:.2f}" for n in neighbors)
                print(f"[RAG] idx={idx}: {len(neighbors)} neighbors (dist: {distances_str})")
                query_text_short = queries[i][:80]
                lines = [f"  For idx={idx} (\"{query_text_short}\"):"]
                for n in neighbors:
                    name_short = n["item_name"][:80] if n["item_name"] else "(no name)"
                    material = n.get("material", "")
                    if material:
                        lines.append(f'    • "{name_short}" (material: {material}) → {n["igor_code"]}')
                    else:
                        lines.append(f'    • "{name_short}" → {n["igor_code"]}')
                blocks.append("\n".join(lines))
            else:
                print(f"[RAG] idx={idx}: 0 neighbors within distance {max_distance}")

    if not found_any:
        return ""

    header = (
        "EXPERT EXPERIENCE — actual edits made by the expert (customer) on products with a similar NAME.\n"
        "This is a REFERENCE hint, not a command. Neighbors are selected ONLY by product name, "
        "so their material, construction method (knit/woven) and gender may differ from the "
        "current product — before adopting a neighbor's code, make sure the product is comparable on "
        "exactly these attributes.\n"
        "If clear attributes of the current product (material, knit/woven, gender, composition) contradict "
        "the neighbor's code — follow the product's attributes, NOT the neighbor's code.\n"
        "A name match by itself is NOT grounds for confidence=high. If the code "
        "was chosen mainly because of a similar neighbor rather than from the product's own attributes — set confidence "
        "no higher than medium.\n\n"
    )
    return header + "\n\n".join(blocks)
