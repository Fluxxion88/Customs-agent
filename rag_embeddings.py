"""RAG embeddings module — батч-расчёт embeddings для corrections.

Использует OpenAI text-embedding-3-small (1536-мерные векторы).
Конкретно: для каждой записи corrections с embedding_status='pending'
и непустым item_name — считает embedding по полю item_name и сохраняет
в БД с embedding_status='synced'. При ошибке OpenAI/network — пометит 'failed'.

См. также:
- pipeline_runner.py (Б.3 будет использовать эти embeddings для retrieval)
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
    """Lazy-инициализация OpenAI клиента. Падает с понятным сообщением если ключа нет."""
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set — RAG sync cannot proceed")
    return OpenAI(api_key=api_key)


def _normalize_text(text: str | None) -> str:
    """Привести item_name к виду пригодному для embedding. Триммим, обрезаем по 2000 chars (OpenAI лимит — 8192 токена, мы кладём с запасом)."""
    if not text:
        return ""
    return text.strip()[:2000]


def embed_pending(
    session: Session,
    batch_size: int = DEFAULT_BATCH_SIZE,
    limit: int | None = None,
) -> dict[str, int]:
    """Посчитать embeddings для всех corrections с embedding_status='pending'.

    Args:
        session: SQLAlchemy session
        batch_size: размер батча для OpenAI (макс 100, лимит API 2048)
        limit: общий лимит правок к обработке (None = всё)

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

    # Батчи по batch_size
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
            # При ошибке всего батча — помечаем все валидные строки этого батча как failed
            logger.exception("OpenAI embeddings call failed for batch starting at %d: %s", batch_start, e)
            for row in valid_rows:
                row.embedding_status = "failed"
                counters["failed"] += 1
                counters["processed"] += 1
            session.commit()
            continue

        # Распределяем результаты обратно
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
    """Вернуть счётчики по embedding_status. Для GET /api/rag/status."""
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


# ─── RAG retrieval (Б.3) ──────────────────────────────────────────────


DEFAULT_RAG_K = 3
DEFAULT_RAG_MAX_DISTANCE = 0.4


def is_rag_enabled() -> bool:
    """Feature flag для RAG-подмешивания. Default: false (безопасный rollout)."""
    return os.environ.get("RAG_ENABLED", "false").lower() in ("true", "1", "yes")


def _build_query_text(item: dict) -> str:
    """Собрать query-текст для embedding из item dict (Phase 3/4 формат).

    Использует те же поля, что и item_name в corrections (Б.1), для семантической симметрии.
    """
    parts = []
    for key in ("type", "brand", "name_ru"):
        val = item.get(key)
        if val:
            parts.append(str(val).strip())
    text = " ".join(parts).strip()
    # Fallback на name_en если name_ru пустой
    if not text:
        parts = []
        for key in ("type", "brand", "name_en"):
            val = item.get(key)
            if val:
                parts.append(str(val).strip())
        text = " ".join(parts).strip()
    return text[:2000]


def embed_queries(texts: list[str]) -> list[list[float] | None]:
    """Batch embedding для retrieval-запросов. Один OpenAI call для всех queries.

    Returns:
        list parallel to texts; None если embedding не удалось получить (общая ошибка → все None).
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
    """Найти top-k правок Игоря, наиболее близких по cosine distance к query_embedding.

    Фильтры:
        - embedding_status = 'synced' (есть вектор, не superseded)
        - was_changed = true (реальная правка, не клик/reset)
        - igor_code IS NOT NULL
        - cosine_distance < max_distance

    Returns:
        list of dicts: [{item_name, igor_code, material, distance}], отсортирован по distance asc.
        material добирается LEFT JOIN на items по item_id (phase3_data->>'material');
        безопасен к NULL (нет item_id / нет phase3_data / нет ключа → "").
    """
    if not query_embedding:
        return []

    from sqlalchemy import text as _sql_text

    # pgvector cosine distance оператор: <=>
    # Возвращает значения 0..2 (0=одинаковые, 2=противоположные)
    # LEFT JOIN на items — только для отображения материала соседа (чтение, без миграций).
    # Фильтры/ORDER BY/LIMIT не меняются.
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

    # pgvector ожидает строку формата '[0.1,0.2,...]'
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
    """Построить RAG-блок для подмешивания в user_prompt.

    Делает один batch embedding call для всех items, потом для каждого item ищет соседей в БД.
    Если ни для одного item не найдено соседей — возвращает "".

    Returns:
        Форматированный текстовый блок (или "" если нет соседей / RAG отключён / ошибка).
    """
    if not items:
        return ""

    # 1. Подготовка query-текстов
    queries = [_build_query_text(item) for item in items]

    # 2. Batch embedding
    embeddings = embed_queries(queries)
    if all(e is None for e in embeddings):
        print("[RAG] all query embeddings failed — skipping RAG for this batch")
        return ""

    # 3. Поиск соседей для каждого item в одной сессии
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
                lines = [f"  Для idx={idx} (\"{query_text_short}\"):"]
                for n in neighbors:
                    name_short = n["item_name"][:80] if n["item_name"] else "(no name)"
                    material = n.get("material", "")
                    if material:
                        lines.append(f'    • "{name_short}" (материал: {material}) → {n["igor_code"]}')
                    else:
                        lines.append(f'    • "{name_short}" → {n["igor_code"]}')
                blocks.append("\n".join(lines))
            else:
                print(f"[RAG] idx={idx}: 0 neighbors within distance {max_distance}")

    if not found_any:
        return ""

    header = (
        "ОПЫТ ЭКСПЕРТА — фактические правки эксперта (заказчика) на похожих по НАЗВАНИЮ товарах.\n"
        "Это СПРАВОЧНАЯ подсказка, а не команда. Соседи подобраны ТОЛЬКО по названию товара, "
        "поэтому материал, способ изготовления (трикотаж/тканое) и пол у них могут отличаться от "
        "текущего товара — прежде чем брать код соседа, убедись, что товар сопоставим именно по "
        "этим признакам.\n"
        "Если явные признаки текущего товара (материал, трикотаж/тканое, пол, состав) противоречат "
        "коду соседа — следуй признакам товара, а НЕ коду соседа.\n"
        "Совпадение по названию само по себе НЕ является основанием для confidence=high. Если код "
        "выбран в основном из-за похожего соседа, а не из атрибутов самого товара — ставь confidence "
        "не выше medium.\n\n"
    )
    return header + "\n\n".join(blocks)
