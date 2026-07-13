"""FastAPI backend for TNVED Classification Agent dashboard."""

import asyncio
import json
import math
import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import openpyxl
from fastapi import FastAPI, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sse_starlette.sse import EventSourceResponse

from column_detector import FIELD_TNVED_CODE, detect_columns
from pipeline_runner import run_pipeline_with_callbacks
from task_manager import CancelledError, TaskManager, MAX_TASKS
from server.services.session_manager import SessionManager

app = FastAPI(title="Customs Classifier")

tm = TaskManager(max_age_seconds=None)
executor = ThreadPoolExecutor(max_workers=2)
session_mgr = SessionManager()

UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "uploads")
OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "outputs")
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)


def _stringify_code(val) -> str:
    if val is None:
        return ""
    if isinstance(val, float):
        if math.isnan(val):
            return ""
        return str(int(val))
    return str(val).strip()


# ── Upload ────────────────────────────────────────────────────────

@app.post("/api/upload")
async def upload_file(file: UploadFile = File(...), custom_filename: str = Form(""), code_base: str = Form("us")):
    # Enforce 3-file limit
    if tm.active_count() >= MAX_TASKS:
        return JSONResponse(
            {"error": f"Maximum {MAX_TASKS} files. Wait for a file to finish or remove it."},
            status_code=429,
        )

    filename = file.filename or "upload.xlsx"
    task_id_prefix = os.urandom(4).hex()
    path = os.path.join(UPLOAD_DIR, f"{task_id_prefix}_{filename}")

    content = await file.read()

    _MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # 50 MB
    if len(content) > _MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File too large: {len(content)/1024/1024:.1f} MB exceeds 50 MB limit",
        )

    with open(path, "wb") as f:
        f.write(content)

    wb = openpyxl.load_workbook(path)
    ws = wb.worksheets[0]
    sheet_count = len(wb.sheetnames)
    headers = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]
    row_count = ws.max_row - 1 if ws.max_row else 0

    fmt = detect_columns(headers)
    has_codes = False
    if fmt.has(FIELD_TNVED_CODE):
        filled = 0
        check_rows = min(row_count, 5)
        for r in range(2, 2 + check_rows):
            val = _stringify_code(ws.cell(r, fmt.get(FIELD_TNVED_CODE) + 1).value)
            if val:
                filled += 1
        has_codes = filled > 0
    wb.close()

    task = tm.create_task(
        input_path=path,
        filename=filename,
        total_rows=row_count,
        has_codes=has_codes,
        sheet_count=sheet_count,
    )

    if code_base not in ("ru", "eu", "us"):
        code_base = "eu"
    task.code_base = code_base

    if custom_filename:
        if not custom_filename.lower().endswith(".xlsx"):
            custom_filename = custom_filename + ".xlsx"
        task.custom_filename = custom_filename

    return {
        "task_id": task.task_id,
        "filename": filename,
        "row_count": row_count,
        "has_codes": has_codes,
        "sheet_count": sheet_count,
    }


# ── Corrections upload ────────────────────────────────────────────

import re as _re
from datetime import datetime as _datetime
from fastapi import HTTPException

CORRECTIONS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "corrections_uploads")
os.makedirs(CORRECTIONS_DIR, exist_ok=True)


def _safe_filename(name: str) -> str:
    return _re.sub(r"[^\w.\-]", "_", name)[:200]


@app.post("/api/upload-corrections")
async def upload_corrections(file: UploadFile = File(...)):
    """Receive Igor's corrected Excel. Match by shipment_id, save Corrections."""
    if not file.filename or not file.filename.lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(status_code=400, detail="Only .xlsx/.xlsm files accepted")

    ts = _datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_name = _safe_filename(file.filename)
    saved_path = os.path.join(CORRECTIONS_DIR, f"{ts}_{safe_name}")

    content = await file.read()

    _MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # 50 MB
    if len(content) > _MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File too large: {len(content)/1024/1024:.1f} MB exceeds 50 MB limit",
        )

    with open(saved_path, "wb") as f:
        f.write(content)

    try:
        from column_detector import (
            FIELD_ORDER_NUM, FIELD_TNVED_CODE, FIELD_URL,
            FIELD_PRODUCT_NAME, FIELD_NAME_RU, FIELD_NAME_EN,
        )

        wb = openpyxl.load_workbook(saved_path, data_only=True)

        # Pick the sheet that has BOTH an order-number column AND an HTS-code column.
        # The declarant sometimes attaches a summary table as the first sheet — it must be skipped.
        ws = None
        fmt = None
        for candidate in wb.worksheets:
            cand_headers = [candidate.cell(1, c).value for c in range(1, candidate.max_column + 1)]
            cand_fmt = detect_columns(cand_headers)
            if cand_fmt.has(FIELD_ORDER_NUM) and cand_fmt.has(FIELD_TNVED_CODE):
                ws = candidate
                fmt = cand_fmt
                break

        if ws is None:
            wb.close()
            raise HTTPException(
                status_code=400,
                detail="No sheet found with both an order-number and an HTS-code column",
            )

        headers = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]
        raw_rows = []
        for r in range(2, ws.max_row + 1):
            raw_rows.append([ws.cell(r, c).value for c in range(1, ws.max_column + 1)])
        wb.close()

        rows = []
        for idx, row in enumerate(raw_rows):
            if all(v is None or (isinstance(v, str) and not v.strip()) for v in row):
                continue
            ship_raw = fmt.extract(row, FIELD_ORDER_NUM)
            code_raw = fmt.extract(row, FIELD_TNVED_CODE)

            url_raw = fmt.extract(row, FIELD_URL) if fmt.has(FIELD_URL) else None
            name_raw = fmt.extract(row, FIELD_PRODUCT_NAME) if fmt.has(FIELD_PRODUCT_NAME) else None
            if name_raw is None and fmt.has(FIELD_NAME_RU):
                name_raw = fmt.extract(row, FIELD_NAME_RU)
            if name_raw is None and fmt.has(FIELD_NAME_EN):
                name_raw = fmt.extract(row, FIELD_NAME_EN)

            ship_id = str(ship_raw).strip() if ship_raw is not None else None
            if ship_id == "":
                ship_id = None
            code = str(code_raw).strip() if code_raw is not None else None
            url = str(url_raw).strip() if url_raw is not None else None
            name = str(name_raw).strip() if name_raw is not None else None
            rows.append({
                "shipment_id": ship_id,
                "igor_code": code,
                "url": url,
                "name": name,
                "row_idx": idx,
            })

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to parse Excel: {e}")

    try:
        from db_writer import record_corrections_upload
        result = record_corrections_upload(
            filename=file.filename,
            saved_path=saved_path,
            rows=rows,
            xlsx_data=content,
        )
        upload_id = result.get("upload_id")
        if upload_id:
            with _SessionLocal() as s:
                affected_run_ids = {
                    c.run_id
                    for c in s.query(_Correction).filter_by(upload_id=upload_id).all()
                }
                for rid in affected_run_ids:
                    upsert_accuracy_snapshot(s, rid)
                s.commit()
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"DB error: {e}")


# ── Run / Item read & edit endpoints ─────────────────────────────

import re as _re2
import tempfile
from datetime import datetime as _dt
from pydantic import BaseModel
from sqlalchemy.orm.attributes import flag_modified
from database import SessionLocal as _SessionLocal
from models import Run as _Run, Item as _Item, Correction as _Correction


def _get_code_col_index(headers: list) -> "int | None":
    if not headers:
        return None
    for i, h in enumerate(headers):
        if h and "код тн вэд" in str(h).lower().strip():
            return i
    return None


@app.get("/api/runs/latest")
async def get_latest_run():
    """Return the most recent run_id, or null if none."""
    try:
        with _SessionLocal() as s:
            run = s.query(_Run).order_by(_Run.id.desc()).first()
            return {"run_id": run.id if run else None}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/runs/{run_id}")
async def get_run_meta(run_id: int):
    """Return run metadata for frontend."""
    try:
        with _SessionLocal() as s:
            run = s.get(_Run, run_id)
            if not run:
                raise HTTPException(status_code=404, detail="Run not found")
            code_column_index = _get_code_col_index(run.headers)
            return {
                "id": run.id,
                "source_filename": run.source_filename,
                "created_at": run.created_at.isoformat() if run.created_at else None,
                "items_count": run.items_count,
                "code_base": run.code_base,
                "prompt_version": run.prompt_version,
                "headers": run.headers,
                "code_column_index": code_column_index,
                "has_original": bool(
                    run.original_output_path and os.path.exists(run.original_output_path)
                ),
            }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/runs/{run_id}/items")
async def get_run_items(run_id: int):
    """Return all items with raw_data for table rendering."""
    try:
        with _SessionLocal() as s:
            run = s.get(_Run, run_id)
            if not run:
                raise HTTPException(status_code=404, detail="Run not found")
            code_column_index = _get_code_col_index(run.headers)
            items = (
                s.query(_Item)
                .filter_by(run_id=run_id)
                .order_by(_Item.item_idx)
                .all()
            )
            return {
                "run_id": run_id,
                "headers": run.headers,
                "code_column_index": code_column_index,
                "items": [
                    {
                        "id": it.id,
                        "item_idx": it.item_idx,
                        "shipment_id": it.shipment_id,
                        "agent_code": it.agent_code,
                        "agent_confidence": it.agent_confidence,
                        "agent_color": it.agent_color,
                        "raw_data": it.raw_data,
                        "last_edited_at": it.last_edited_at.isoformat() if it.last_edited_at else None,
                        "is_edited": it.last_edited_at is not None,
                        "is_reviewed": it.is_reviewed,
                    }
                    for it in items
                ],
            }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


class CellUpdate(BaseModel):
    column_index: int
    value: "str | None" = None


@app.patch("/api/items/{item_id}/cell")
async def update_cell(item_id: int, update: CellUpdate):
    """Update a single cell in item.raw_data. Code column triggers Correction record."""
    try:
        with _SessionLocal() as s:
            item = s.get(_Item, item_id)
            if not item:
                raise HTTPException(status_code=404, detail="Item not found")

            run = s.get(_Run, item.run_id)
            if not run or not run.headers:
                raise HTTPException(status_code=400, detail="Run has no headers")

            if not (0 <= update.column_index < len(run.headers)):
                raise HTTPException(status_code=400, detail=f"column_index out of range (0..{len(run.headers)-1})")

            code_col = _get_code_col_index(run.headers)
            is_code = update.column_index == code_col

            was_changed = False
            if is_code:
                val = (update.value or "").strip()
                if val and not _re2.fullmatch(r"\d{10}", val):
                    raise HTTPException(status_code=400, detail="Code must be exactly 10 digits")
                from pipeline_runner import normalize_code
                igor_norm = normalize_code(val) if val else None
                agent_norm = normalize_code(item.agent_code)
                was_changed = bool(igor_norm) and (igor_norm != agent_norm)
                # Diagnostic log of a code edit (a safeguard against a row↔item binding bug).
                # If the logs start showing mass chapter changes on irrelevant products
                # (e.g. cream → apparel code) — it means the edit is landing on the wrong item.
                _chap_old = (agent_norm or "")[:2]
                _chap_new = (igor_norm or "")[:2]
                _chap_flag = " ⚠CHAPTER-CHANGE" if (_chap_old and _chap_new and _chap_old != _chap_new) else ""
                print(
                    f"[EDIT] item={item.id} idx={item.item_idx} "
                    f"'{(item.product_name or '')[:40]}' "
                    f"agent={agent_norm} -> igor={igor_norm}"
                    f"{_chap_flag}",
                    flush=True,
                )
                # Supersede previous edits of this item — so only the latest code reaches RAG (B.1.1)
                s.query(_Correction).filter(
                    _Correction.item_id == item.id,
                    _Correction.embedding_status.in_(["pending", "synced", "failed"])
                ).update(
                    {"embedding_status": "superseded"},
                    synchronize_session=False,
                )

                # Denormalized fields for RAG (B.1)
                _phase3 = item.phase3_data if isinstance(item.phase3_data, dict) else {}
                _phase4 = item.phase4_data if isinstance(item.phase4_data, dict) else {}
                _phase45 = item.phase45_data if isinstance(item.phase45_data, dict) else {}
                _dec_code = _phase45.get("code") if item.phase45_used else None

                s.add(_Correction(
                    item_id=item.id,
                    run_id=item.run_id,
                    igor_code=igor_norm or agent_norm,
                    was_changed=was_changed,
                    corrected_filename="in-app edit",
                    upload_id=None,
                    code_agent=item.agent_code,
                    item_name=item.product_name,
                    item_url=item.site_url,
                    cls_code=_phase3.get("code"),
                    ver_code=_phase4.get("verify_code"),
                    dec_code=_dec_code,
                    agent_color=item.agent_color,
                    embedding_status="pending",
                ))

            if is_code:
                item.is_reviewed = True

            new_raw = list(item.raw_data) if item.raw_data else [None] * len(run.headers)
            new_raw[update.column_index] = update.value
            item.raw_data = new_raw
            flag_modified(item, "raw_data")
            item.last_edited_at = _dt.now()

            upsert_accuracy_snapshot(s, item.run_id)
            s.commit()

            return {
                "item_id": item_id,
                "column_index": update.column_index,
                "value": update.value,
                "is_code_column": is_code,
                "was_changed": was_changed,
                "last_edited_at": item.last_edited_at.isoformat(),
                "is_reviewed": item.is_reviewed,
            }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


class ReviewUpdate(BaseModel):
    is_reviewed: bool


@app.patch("/api/items/{item_id}/review")
async def update_review(item_id: int, update: ReviewUpdate):
    """Toggle the 'reviewed' flag on an item."""
    try:
        with _SessionLocal() as s:
            item = s.get(_Item, item_id)
            if not item:
                raise HTTPException(status_code=404, detail="Item not found")
            item.is_reviewed = bool(update.is_reviewed)
            s.commit()
            return {
                "item_id": item_id,
                "is_reviewed": item.is_reviewed,
            }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/items/{item_id}/reset-code")
async def reset_code(item_id: int):
    """Reset the HTS code cell back to agent_code."""
    try:
        with _SessionLocal() as s:
            item = s.get(_Item, item_id)
            if not item:
                raise HTTPException(status_code=404, detail="Item not found")

            run = s.get(_Run, item.run_id)
            if not run or not run.headers:
                raise HTTPException(status_code=400, detail="Run has no headers")

            code_col = _get_code_col_index(run.headers)
            if code_col is None:
                raise HTTPException(status_code=400, detail="Code column not found in headers")

            from pipeline_runner import normalize_code
            new_raw = list(item.raw_data) if item.raw_data else [None] * len(run.headers)
            new_raw[code_col] = item.agent_code
            item.raw_data = new_raw
            flag_modified(item, "raw_data")
            item.last_edited_at = _dt.now()

            # Supersede previous edits of this item (B.1.1)
            s.query(_Correction).filter(
                _Correction.item_id == item.id,
                _Correction.embedding_status.in_(["pending", "synced", "failed"])
            ).update(
                {"embedding_status": "superseded"},
                synchronize_session=False,
            )

            # Denormalized fields for RAG (B.1)
            _phase3 = item.phase3_data if isinstance(item.phase3_data, dict) else {}
            _phase4 = item.phase4_data if isinstance(item.phase4_data, dict) else {}
            _phase45 = item.phase45_data if isinstance(item.phase45_data, dict) else {}
            _dec_code = _phase45.get("code") if item.phase45_used else None

            s.add(_Correction(
                item_id=item.id,
                run_id=item.run_id,
                igor_code=normalize_code(item.agent_code),
                was_changed=False,
                corrected_filename="in-app reset",
                upload_id=None,
                code_agent=item.agent_code,
                item_name=item.product_name,
                item_url=item.site_url,
                cls_code=_phase3.get("code"),
                ver_code=_phase4.get("verify_code"),
                dec_code=_dec_code,
                agent_color=item.agent_color,
                embedding_status="pending",
            ))

            upsert_accuracy_snapshot(s, item.run_id)
            s.commit()

            return {
                "item_id": item_id,
                "code": item.agent_code,
                "last_edited_at": item.last_edited_at.isoformat(),
            }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ─── RAG endpoints (B.2) ──────────────────────────────────────────────
from fastapi import Depends as _Depends  # noqa: E402 — needed here for RAG auth
from auth import require_admin  # noqa: E402


@app.get("/api/rag/status")
async def rag_status(_user: str = _Depends(require_admin)):
    """Return counts by embedding_status in corrections (admin-only).

    Returns:
        {total, pending, synced, superseded, failed, skipped}
    """
    try:
        from rag_embeddings import status_counts
        with _SessionLocal() as s:
            return status_counts(s)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"RAG status failed: {e}")


@app.post("/api/rag/sync")
async def rag_sync(
    batch_size: int = 100,
    limit: int | None = None,
    _user: str = _Depends(require_admin),
):
    """Compute embeddings for all corrections with embedding_status='pending'.

    Query params:
        batch_size: OpenAI batch size (default 100, max 2048)
        limit: total limit of edits to process (default all)

    Returns:
        {processed, succeeded, failed, skipped}
    """
    if batch_size < 1 or batch_size > 2048:
        raise HTTPException(status_code=400, detail="batch_size must be 1..2048")
    if limit is not None and limit < 1:
        raise HTTPException(status_code=400, detail="limit must be >= 1")

    try:
        from rag_embeddings import embed_pending
        with _SessionLocal() as s:
            result = embed_pending(s, batch_size=batch_size, limit=limit)
            return result
    except RuntimeError as e:
        # OPENAI_API_KEY not set
        raise HTTPException(status_code=503, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"RAG sync failed: {e}")


# ─── Exa endpoints (A.3) ──────────────────────────────────────────────


@app.get("/api/exa/stats")
async def exa_stats(_user: str = _Depends(require_admin)):
    """Lifetime stats for Exa.ai usage (admin-only).

    Returns:
        total_calls — entries in exa_cache (lifetime API calls)
        total_hits — sum(hit_count) - total_calls (cache hits across all entries)
        hit_rate — % of lookups that hit cache
        entries_total / entries_expired / entries_active
        calls_today / calls_7d — API calls in window (by created_at)
        est_cost_usd — total_calls * 0.012 (Deep Search price)
    """
    from datetime import datetime, timedelta
    from sqlalchemy import func as _func
    try:
        from database import SessionLocal
        from models import ExaCache
        with SessionLocal() as s:
            now = datetime.utcnow()

            entries_total = s.query(_func.count(ExaCache.id)).scalar() or 0
            entries_expired = (
                s.query(_func.count(ExaCache.id))
                .filter(ExaCache.expires_at <= now)
                .scalar() or 0
            )
            entries_active = entries_total - entries_expired

            sum_hits = s.query(_func.coalesce(_func.sum(ExaCache.hit_count), 0)).scalar() or 0
            total_calls = int(entries_total)
            total_hits = max(0, int(sum_hits) - total_calls)
            total_lookups = total_calls + total_hits
            hit_rate = (total_hits / total_lookups * 100.0) if total_lookups > 0 else 0.0

            today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
            calls_today = (
                s.query(_func.count(ExaCache.id))
                .filter(ExaCache.created_at >= today_start)
                .scalar() or 0
            )
            calls_7d = (
                s.query(_func.count(ExaCache.id))
                .filter(ExaCache.created_at >= now - timedelta(days=7))
                .scalar() or 0
            )

            return {
                "total_calls": total_calls,
                "total_hits": total_hits,
                "hit_rate": round(hit_rate, 1),
                "entries_total": int(entries_total),
                "entries_expired": int(entries_expired),
                "entries_active": int(entries_active),
                "calls_today": int(calls_today),
                "calls_7d": int(calls_7d),
                "est_cost_usd": round(total_calls * 0.012, 4),
            }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Exa stats failed: {e}")


@app.get("/api/exa/cache")
async def exa_cache_list(
    limit: int = 20,
    offset: int = 0,
    used_only: bool = False,
    search: str | None = None,
    _user: str = _Depends(require_admin),
):
    """List exa_cache entries with filters and pagination (admin-only).

    Query params:
        limit: 1..100 (default 20)
        offset: >=0 (default 0)
        used_only: bool — only entries with hit_count > 1 (actually reused)
        search: ILIKE substring in query_text

    Returns:
        {total, filtered_total, limit, offset, items: [...]}
    """
    if limit < 1 or limit > 100:
        raise HTTPException(status_code=400, detail="limit must be 1..100")
    if offset < 0:
        raise HTTPException(status_code=400, detail="offset must be >= 0")

    from datetime import datetime
    from sqlalchemy import func as _func
    try:
        from database import SessionLocal
        from models import ExaCache
        with SessionLocal() as s:
            total = s.query(_func.count(ExaCache.id)).scalar() or 0

            q = s.query(ExaCache)
            if used_only:
                q = q.filter(ExaCache.hit_count > 1)
            if search:
                q = q.filter(ExaCache.query_text.ilike("%" + search + "%"))

            filtered_total = q.count()

            rows = (
                q.order_by(ExaCache.hit_count.desc(), ExaCache.id.desc())
                .offset(offset)
                .limit(limit)
                .all()
            )

            now = datetime.utcnow()
            items = []
            for r in rows:
                fields = []
                if isinstance(r.fields_extracted, dict):
                    fields = r.fields_extracted.get("filled", []) or []
                items.append({
                    "id": r.id,
                    "query_text": r.query_text or "",
                    "fields_filled": fields,
                    "hit_count": int(r.hit_count or 1),
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                    "expires_at": r.expires_at.isoformat() if r.expires_at else None,
                    "expired": bool(r.expires_at and r.expires_at <= now),
                })

            return {
                "total": int(total),
                "filtered_total": int(filtered_total),
                "limit": limit,
                "offset": offset,
                "items": items,
            }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Exa cache list failed: {e}")


@app.post("/api/exa/clear-expired")
async def exa_clear_expired(_user: str = _Depends(require_admin)):
    """Delete expired entries from exa_cache (admin-only)."""
    from datetime import datetime
    try:
        from database import SessionLocal
        from models import ExaCache
        with SessionLocal() as s:
            now = datetime.utcnow()
            n = (
                s.query(ExaCache)
                .filter(ExaCache.expires_at <= now)
                .delete(synchronize_session=False)
            )
            s.commit()
            return {"deleted": int(n)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Clear expired failed: {e}")


@app.post("/api/exa/clear-all")
async def exa_clear_all(_user: str = _Depends(require_admin)):
    """DELETE FROM exa_cache (admin-only). DANGEROUS — drops the entire cache."""
    try:
        from database import SessionLocal
        from models import ExaCache
        with SessionLocal() as s:
            n = s.query(ExaCache).delete(synchronize_session=False)
            s.commit()
            return {"deleted": int(n)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Clear all failed: {e}")


@app.get("/api/runs/{run_id}/download/edited")
async def download_edited(run_id: int):
    """Download edited version of the run as XLSX."""
    try:
        with _SessionLocal() as s:
            run = s.get(_Run, run_id)
            if not run:
                raise HTTPException(status_code=404, detail="Run not found")
            if not run.headers:
                raise HTTPException(status_code=400, detail="Run has no headers")

            items = (
                s.query(_Item)
                .filter_by(run_id=run_id)
                .order_by(_Item.item_idx)
                .all()
            )

            from openpyxl import Workbook
            from openpyxl.styles import PatternFill
            GREEN_FILL = PatternFill(start_color="E6F4EA", end_color="E6F4EA", fill_type="solid")
            YELLOW_FILL = PatternFill(start_color="FEF7E0", end_color="FEF7E0", fill_type="solid")
            REVIEWED_FILL = PatternFill(start_color="FECACA", end_color="FECACA", fill_type="solid")

            wb = Workbook()
            ws = wb.active
            ws.append(run.headers)
            for it in items:
                row = it.raw_data if it.raw_data else [None] * len(run.headers)
                ws.append(row)
                excel_row_idx = ws.max_row
                if it.is_reviewed:
                    fill = REVIEWED_FILL
                elif it.agent_color == "green":
                    fill = GREEN_FILL
                elif it.agent_color == "yellow":
                    fill = YELLOW_FILL
                else:
                    fill = None
                if fill is not None:
                    for col_idx in range(1, len(run.headers) + 1):
                        ws.cell(row=excel_row_idx, column=col_idx).fill = fill

            tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".xlsx")
            wb.save(tmp.name)
            wb.close()
            tmp.close()

        return FileResponse(
            tmp.name,
            filename=f"classified_{run.source_filename}",
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/runs/{run_id}/download/original")
async def download_original(run_id: int):
    """Download the original unedited audit copy. Falls back to DB BLOB if disk file missing."""
    from io import BytesIO
    from fastapi.responses import StreamingResponse

    try:
        with _SessionLocal() as s:
            run = s.get(_Run, run_id)
            if not run:
                raise HTTPException(status_code=404, detail="Run not found")

            # 1. Fast path: file still on disk
            if run.original_output_path and os.path.exists(run.original_output_path):
                return FileResponse(
                    run.original_output_path,
                    filename=f"original_{run.source_filename}",
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )

            # 2. Fallback: DB BLOB (survives container restart)
            if run.original_xlsx_data:
                fname = f"original_{run.source_filename or f'run_{run_id}.xlsx'}"
                return StreamingResponse(
                    BytesIO(run.original_xlsx_data),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{fname}"'},
                )

            raise HTTPException(
                status_code=404,
                detail="Original file not available (disk file missing, no DB backup for this run)",
            )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ── Start processing ──────────────────────────────────────────────

@app.post("/api/start/{task_id}")
async def start_processing(task_id: str, request: Request):
    # Accept optional JSON body with pre_run_instruction
    body = {}
    try:
        body = await request.json()
    except Exception:
        pass

    pre_run_instruction = body.get("pre_run_instruction") if body else None
    custom_fn = body.get("custom_filename") if body else None

    task = tm.get_task(task_id)
    if not task:
        return JSONResponse({"error": "Task not found"}, status_code=404)

    if task.status == "processing":
        return JSONResponse({"error": "Already processing"}, status_code=409)

    if task.status == "completed":
        return JSONResponse({"error": "Already completed"}, status_code=409)

    task.status = "processing"
    task._start_time = time.time()
    task.output_path = os.path.join(OUTPUT_DIR, f"{task_id}_output.xlsx")

    if custom_fn:
        if not custom_fn.lower().endswith(".xlsx"):
            custom_fn += ".xlsx"
        task.custom_filename = custom_fn

    if pre_run_instruction:
        task.logs.append(f"[PR] Pre-run instruction: {pre_run_instruction}")

    # Update session context
    session_mgr.update_context(task_id, {
        "status": "processing",
        "input_files": [{"filename": task.filename, "path": task.input_path, "size": 0}],
        "parameters": {"code_base": task.code_base, "custom_filename": getattr(task, 'custom_filename', '')},
    })

    callback = tm.make_callback(task)
    cancel_check = tm.make_cancel_check(task)

    def run_in_thread():
        try:
            run_pipeline_with_callbacks(
                task.input_path, task.output_path, callback,
                mode="fill", cancel_check=cancel_check,
                code_base=task.code_base,
            )
            session_mgr.update_context(task_id, {
                "status": "completed",
                "pre_run_instruction": pre_run_instruction or "",
                "output": {
                    "path": task.output_path,
                    "filename": task.custom_filename or f"classified_{task.filename}",
                    "type": ".xlsx",
                    "size": os.path.getsize(task.output_path) if os.path.exists(task.output_path) else 0,
                    "key_data": f"{task.verified} verified, {task.flagged} flagged",
                },
                "current_version": 1,
            })
            session_mgr.add_version(task_id, {
                "version": 1,
                "filename": task.custom_filename or f"classified_{task.filename}",
                "path": task.output_path,
                "size": os.path.getsize(task.output_path) if os.path.exists(task.output_path) else 0,
                "change": "Original classification",
            })
        except CancelledError:
            task.status = "cancelled"
            task.logs.append("Stopped by user")
            if task._start_time:
                task.elapsed_seconds = time.time() - task._start_time
            session_mgr.update_context(task_id, {"status": "idle"})
        except Exception as e:
            task.error = str(e)
            task.status = "failed"
            task.logs.append(f"Error: {str(e)}")
            if task._start_time:
                task.elapsed_seconds = time.time() - task._start_time
            session_mgr.update_context(task_id, {"status": "error"})

    executor.submit(run_in_thread)
    return {"status": "started", "task_id": task_id}


# ── Tasks list ───────────────────────────────────────────────────

@app.get("/api/tasks")
async def list_tasks():
    result = []
    for t in tm.tasks.values():
        task_data = {
            "task_id": t.task_id,
            "filename": t.filename,
            "status": t.status,
            "total_rows": t.total_rows,
            "processed_rows": t.processed_rows,
            "verified": t.verified,
            "flagged": t.flagged,
            "has_output": bool(t.output_path and os.path.exists(t.output_path)),
            "custom_filename": t.custom_filename or None,
            "code_base": t.code_base,
            "phase": t.phase,
            "error": t.error,
            "created_at": t.created_at,
            "progress": t.progress,
            "phase_status": getattr(t, "phase_status", ""),
            "last_logs": getattr(t, "last_logs", []),
            "elapsed_seconds": round(t.elapsed_seconds, 1) if t.elapsed_seconds else (
                round(time.time() - t._start_time, 1) if t._start_time else 0
            ),
            "run_id": t.run_id,
        }
        # Attach versions from SessionManager
        try:
            session = session_mgr.get_or_create_session(t.task_id)
            if session and session.versions:
                task_data["versions"] = session.versions
        except Exception:
            pass
        result.append(task_data)
    return result


# ── Status (polling) ──────────────────────────────────────────────

@app.get("/api/status/{task_id}")
async def task_status(task_id: str, log_from: int = Query(0, ge=0)):
    task = tm.get_task(task_id)
    if not task:
        return JSONResponse({"error": "Task not found"}, status_code=404)

    logs = task.logs[log_from:]
    pct = 0.0
    if task.progress.get("total", 0) > 0:
        pct = round(task.progress["current"] / task.progress["total"] * 100, 1)

    return {
        "task_id": task.task_id,
        "status": task.status,
        "progress": task.progress,
        "progress_pct": pct,
        "phase": task.phase,
        "logs": logs,
        "log_total": len(task.logs),
        "total_rows": task.total_rows,
        "processed_rows": task.processed_rows,
        "verified": task.verified,
        "flagged": task.flagged,
        "filename": task.filename,
        "has_codes": task.has_codes,
        "code_base": task.code_base,
        "error": task.error,
        "elapsed_seconds": round(task.elapsed_seconds, 1) if task.elapsed_seconds else (
            round(time.time() - task._start_time, 1) if task._start_time else 0
        ),
        "stats": task.stats if task.status == "completed" else None,
        "created_at": task.created_at,
        "run_id": task.run_id,
    }


# ── Cancel ────────────────────────────────────────────────────────

@app.post("/api/cancel/{task_id}")
async def cancel_task(task_id: str):
    task = tm.get_task(task_id)
    if not task:
        return JSONResponse({"error": "Task not found"}, status_code=404)

    if tm.cancel_task(task_id):
        return {"status": "cancelled"}
    return JSONResponse({"error": "Task is not processing"}, status_code=400)


# ── Remove task ──────────────────────────────────────────────────

@app.delete("/api/tasks/{task_id}")
async def remove_task(task_id: str):
    # Delete version files from SessionManager before removing task
    try:
        session = session_mgr.get_or_create_session(task_id)
        if session:
            for v in list(session.versions):
                p = v.get("path", "")
                if p and os.path.exists(p):
                    try:
                        os.remove(p)
                    except OSError:
                        pass
    except Exception:
        pass
    if tm.remove_task(task_id):
        return {"status": "removed"}
    return JSONResponse({"error": "Task not found"}, status_code=404)


@app.post("/api/tasks/cleanup")
async def cleanup_tasks():
    """Remove all completed, failed, and cancelled tasks from memory."""
    removed = []
    for tid in list(tm.tasks.keys()):
        t = tm.tasks[tid]
        if t.status in ("completed", "failed", "cancelled"):
            tm.remove_task(tid)
            removed.append(tid)
    return {"removed": len(removed)}


# ── Download ──────────────────────────────────────────────────────

@app.get("/api/download/{task_id}/v/{version}")
async def download_version(task_id: str, version: int):
    """Download a specific version of the output file."""
    session = session_mgr.get_or_create_session(task_id)
    for v in session.versions:
        if v.get("version") == version:
            path = v.get("path", "")
            if path and os.path.exists(path):
                return FileResponse(
                    path,
                    filename=v.get("filename", f"output_v{version}.xlsx"),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
    return JSONResponse({"error": "Version not found"}, status_code=404)


@app.get("/api/download/{task_id}")
async def download_file(task_id: str):
    """Download the latest version of the output file (checks SessionManager first)."""
    # Prefer SessionManager — may have a newer version from follow-up edits
    session = session_mgr.get_or_create_session(task_id)
    if isinstance(session.context.output, dict) and session.context.output.get("path"):
        path = session.context.output["path"]
        if os.path.exists(path):
            filename = session.context.output.get("filename", "output.xlsx")
            return FileResponse(
                path,
                filename=filename,
                media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
    # Fallback to TaskManager original output
    task = tm.get_task(task_id)
    if not task or not task.output_path or task.status != "completed":
        return JSONResponse({"error": "File not ready"}, status_code=404)
    name = task.custom_filename or f"classified_{task.filename}"
    return FileResponse(
        task.output_path,
        filename=name,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@app.get("/api/preview/{task_id}")
async def preview_file(task_id: str, version: int = 0):
    """Read output xlsx and return rows for the table UI."""
    session = session_mgr.get_or_create_session(task_id)

    path = None

    # Try session.versions first
    if version > 0:
        for v in session.versions:
            if v.get("version") == version:
                path = v.get("path")
                break

    # v1 fallback: original pipeline output (always reliable)
    if not path and version == 1:
        task = tm.get_task(task_id)
        if task and task.output_path and os.path.exists(task.output_path):
            path = task.output_path

    # version=0 (latest) or version not found → use session context
    if not path:
        if isinstance(session.context.output, dict):
            path = session.context.output.get("path", "")

    # Final fallback: original task output
    if not path:
        task = tm.get_task(task_id)
        if task and task.output_path:
            path = task.output_path

    if not path or not os.path.exists(path):
        return {"rows": [], "headers": [], "version": 0, "filename": ""}

    # Determine display filename
    display_filename = ""
    if version > 0:
        for v in session.versions:
            if v.get("version") == version:
                display_filename = v.get("filename", "")
                break
    if not display_filename and isinstance(session.context.output, dict):
        display_filename = session.context.output.get("filename", "")
    if not display_filename:
        display_filename = os.path.basename(path)

    wb = openpyxl.load_workbook(path)  # read_only=False required to read cell fill styles
    ws = wb.active

    headers = []
    for col in range(1, ws.max_column + 1):
        val = ws.cell(1, col).value
        if val is not None:
            headers.append(str(val))

    def _row_color(xlsx_row: int) -> str:
        """Determine row color from the fill of the first cell."""
        try:
            fill = ws.cell(xlsx_row, 1).fill
            if fill and fill.fill_type not in (None, "none"):
                rgb = str(fill.start_color.rgb or "")
                rgb = rgb.lstrip("0") if len(rgb) == 8 else rgb  # strip alpha prefix
                if rgb.upper() in ("C6EFCE",):
                    return "green"
                if rgb.upper() in ("FFCCCC", "FFEB9C"):
                    return "yellow"
        except Exception:
            pass
        return "white"

    rows = []
    for row in range(2, ws.max_row + 1):
        row_data: dict = {}
        for col in range(1, ws.max_column + 1):
            header = ws.cell(1, col).value
            val = ws.cell(row, col).value
            if header is not None:
                row_data[str(header)] = str(val) if val is not None else ""
        row_data["_row_color"] = _row_color(row)
        rows.append(row_data)

    wb.close()
    # Return the actual version loaded (requested version, or current if latest was used)
    returned_version = version if version > 0 else session.context.current_version
    return {
        "headers": headers,
        "rows": rows,
        "version": returned_version,
        "filename": display_filename,
    }


# ── SSE Stream ───────────────────────────────────────────────────

@app.get("/api/stream/{task_id}")
async def stream_task(task_id: str):
    task = tm.get_task(task_id)
    if not task:
        return JSONResponse({"error": "Task not found"}, status_code=404)

    async def event_generator():
        log_offset = 0
        last_progress = None

        while task.status in ("uploaded", "queued", "processing"):
            new_logs = task.logs[log_offset:]
            for line in new_logs:
                yield {
                    "event": "log",
                    "data": json.dumps({"line": line}, ensure_ascii=False),
                }
            log_offset += len(new_logs)

            if task.progress and task.progress != last_progress:
                last_progress = dict(task.progress)
                prog_data = dict(last_progress)
                prog_data["verified"] = task.verified
                prog_data["flagged"] = task.flagged
                yield {
                    "event": "progress",
                    "data": json.dumps(prog_data, ensure_ascii=False),
                }

            await asyncio.sleep(1)

        # Drain remaining logs
        remaining = task.logs[log_offset:]
        for line in remaining:
            yield {
                "event": "log",
                "data": json.dumps({"line": line}, ensure_ascii=False),
            }

        # Final event
        if task.status == "completed":
            yield {
                "event": "complete",
                "data": json.dumps({
                    "total": task.total_rows,
                    "verified": task.verified,
                    "flagged": task.flagged,
                    "elapsed_seconds": round(task.elapsed_seconds, 1),
                    "run_id": task.run_id,
                }, ensure_ascii=False),
            }
        elif task.status == "failed":
            yield {
                "event": "error",
                "data": json.dumps({"line": task.error or "Unknown error"}, ensure_ascii=False),
            }
        elif task.status == "cancelled":
            yield {
                "event": "error",
                "data": json.dumps({"line": "Processing stopped"}, ensure_ascii=False),
            }

    return EventSourceResponse(event_generator(), ping=15)


# ── Health ────────────────────────────────────────────────────────

@app.get("/api/health")
async def health():
    return {"status": "ok"}


# ── Follow-Up Agent ───────────────────────────────────────────────

from server.followup.followup_llm import call_followup_agent
from server.followup.skill_executor import execute_skill as _execute_skill

_agent_identity_path = os.path.join(os.path.dirname(__file__), "server", "followup", "agent-identity.md")


def _load_agent_identity() -> str:
    try:
        with open(_agent_identity_path, "r", encoding="utf-8") as f:
            return f.read()
    except Exception:
        return "Follow-up agent for CUSTOMS CLASSIFIER. Help users edit classification results."


SKILL_MANIFEST = """
- change-code: Change HS code for a specific row. Triggers: "change code", "update code", "set code"
- mark-verified: Mark rows as verified (green). Triggers: "confirm", "mark verified", "mark green", "make green"
- mark-flagged: Mark rows as flagged (yellow). Triggers: "flag", "mark flagged", "mark yellow", "make yellow"
- edit-cell: Change any cell value by row number and column name
- rerun-with-changes: Rerun the full pipeline with different parameters (ALWAYS generate plan first)
- replace-text: Find and replace text across the file
- bulk-edit-xlsx: Universal xlsx editor — set_code for rows, set_all_in_column (overwrite every cell in a column), set_cell, replace_in_column, delete_rows, mark_verified, mark_flagged. Use set_all_in_column when user says "replace all X with Y" or "set all codes to N". Triggers: "change row code", "edit row", "delete row", "replace all", "confirm all yellow", "mark yellow", "bulk replace", "bulk edit", "delete row", "replace all"
"""


def _build_ctx_dict(session) -> dict:
    ctx = session.context
    return {
        "output": ctx.output if isinstance(ctx.output, dict) else {},
        "current_version": ctx.current_version,
        "parameters": ctx.parameters,
        "input_files": ctx.input_files,
    }


def _sync_session_from_task(task_id: str) -> None:
    """Populate session context from TaskManager if session output is missing."""
    session = session_mgr.get_or_create_session(task_id)
    if session.context.output and session.context.output.get("path"):
        return  # already populated

    task = tm.get_task(task_id)
    if not task or task.status != "completed" or not task.output_path:
        return

    output_path = task.output_path
    if not os.path.isabs(output_path):
        output_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), output_path)

    display_filename = getattr(task, "custom_filename", "") or f"classified_{task.filename}"
    session_mgr.update_context(task_id, {
        "status": "completed",
        "output": {
            "path": output_path,
            "filename": display_filename,
            "type": ".xlsx",
            "size": os.path.getsize(output_path) if os.path.exists(output_path) else 0,
            "key_data": f"{task.verified} verified, {task.flagged} flagged",
        },
        "current_version": max(1, len(session.versions)),  # don't reset to 1 if already has versions
        "input_files": [{"filename": task.filename, "path": task.input_path}],
        "parameters": {
            "code_base": task.code_base,
            "custom_filename": getattr(task, "custom_filename", ""),  # preserve for version naming
        },
    })

    # Only add v1 if no versions exist at all
    existing_versions = {v.get("version") for v in session.versions}
    if 1 not in existing_versions:
        session_mgr.add_version(task_id, {
            "version": 1,
            "filename": display_filename,
            "path": output_path,
            "size": os.path.getsize(output_path) if os.path.exists(output_path) else 0,
            "change": "Original classification",
        })


@app.post("/api/followup/chat")
async def followup_chat(body: dict):
    import traceback as _tb
    task_id = body.get("session_id") or body.get("task_id") or ""
    message = body.get("message", "").strip()

    if not task_id or not message:
        return JSONResponse({"error": "Missing session_id or message"}, status_code=400)

    print(f"\n[FOLLOWUP] === New message | task={task_id} ===")
    print(f"[FOLLOWUP] Message: {message}")

    # Fallback: populate session from TaskManager if output is missing
    _sync_session_from_task(task_id)

    session = session_mgr.get_or_create_session(task_id)
    task = tm.get_task(task_id)
    print(f"[FOLLOWUP] Session output: {session.context.output}")
    print(f"[FOLLOWUP] Task status: {task.status if task else 'NO TASK'} | output_path: {task.output_path if task else 'N/A'}")

    session_mgr.add_chat_message(task_id, "user", message)

    agent_identity = _load_agent_identity()
    session_context_md = session_mgr.render_context_markdown(task_id)
    chat_history = session.chat_history[-20:]

    # ── Read output file headers so the LLM knows exact column names ──────────
    _output_path = ""
    if isinstance(session.context.output, dict):
        _output_path = session.context.output.get("path", "")

    _file_info = ""
    if _output_path and os.path.exists(_output_path):
        try:
            import openpyxl as _openpyxl
            _wb = _openpyxl.load_workbook(_output_path, read_only=True)
            _ws = _wb.active
            _headers = []
            for _c in range(1, _ws.max_column + 1):
                _v = _ws.cell(1, _c).value
                if _v:
                    _headers.append(f"  Col {_c}: \"{_v}\"")
            _sample_rows = []
            for _r in range(2, min(5, _ws.max_row + 1)):
                _row_data = {}
                for _c in range(1, _ws.max_column + 1):
                    _h = _ws.cell(1, _c).value
                    _val = _ws.cell(_r, _c).value
                    if _h and _val is not None:
                        _row_data[str(_h)] = str(_val)[:60]
                _sample_rows.append(_row_data)
            _row_count = max(0, (_ws.max_row or 1) - 1)
            _wb.close()
            _file_info = (
                "\n## Output File Structure\n"
                f"File: {os.path.basename(_output_path)}\n"
                f"Rows: {_row_count}\n"
                "Columns:\n"
                + "\n".join(_headers)
                + "\n\nSample data (first 3 rows):\n"
                + "\n".join(str(r) for r in _sample_rows)
                + "\n"
            )
            print(f"[FOLLOWUP] File structure injected: {len(_headers)} cols, {_row_count} rows")
        except Exception as _fe:
            _file_info = f"\n## Output File: error reading — {_fe}\n"
            print(f"[FOLLOWUP] Could not read file headers: {_fe}")

    session_context_with_file = session_context_md + _file_info
    # ─────────────────────────────────────────────────────────────────────────

    llm_result = call_followup_agent(
        agent_identity=agent_identity,
        session_context=session_context_with_file,
        skill_manifest=SKILL_MANIFEST,
        chat_history=chat_history,
        user_message=message,
    )

    print(f"[FOLLOWUP] LLM action: {llm_result.get('action')}")

    reply = llm_result.get("reply", "Done.")
    action = llm_result.get("action")
    response = {"reply": reply, "action": None}

    if action:
        atype = action.get("type", "clarify")

        if atype == "executed":
            skill_id = action.get("skill", "")
            params = action.get("params") or {}

            if skill_id:
                ctx_dict = _build_ctx_dict(session)
                print(f"[FOLLOWUP] Executing skill={skill_id} | params={params}")
                print(f"[FOLLOWUP] Skill ctx output_path: {ctx_dict.get('output', {}).get('path', 'MISSING')}")
                try:
                    result = _execute_skill(skill_id, params, ctx_dict, task_manager=tm, task_id=task_id)
                except Exception as _exc:
                    print(f"[FOLLOWUP] Skill EXCEPTION: {_exc}")
                    _tb.print_exc()
                    result = {"success": False, "error": str(_exc)}
                print(f"[FOLLOWUP] Skill result: {result}")

                if result.get("success"):
                    print(f"[FOLLOWUP] Session updated: v{result['new_version']} → {result['new_file_path']}")
                    session_mgr.update_context(task_id, {
                        "output": {
                            "path": result["new_file_path"],
                            "filename": result["new_filename"],
                            "type": ".xlsx",
                            "size": result.get("file_size", 0),
                            "key_data": result.get("changes_summary", ""),
                        },
                        "current_version": result["new_version"],
                    })
                    session_mgr.add_version(task_id, {
                        "version": result["new_version"],
                        "filename": result["new_filename"],
                        "path": result["new_file_path"],
                        "size": result.get("file_size", 0),
                        "change": result.get("changes_summary", ""),
                    })
                    reply = f"{reply}\n\n✅ {result['changes_summary']} (v{result['new_version']})"
                else:
                    reply = f"{reply}\n\n❌ {result.get('error', 'Unknown error')}"

                response["action"] = {"type": "executed", "skill": skill_id, "result": result}

        elif atype == "plan":
            plan = action.get("plan") or {}
            if plan:
                import uuid as _uuid
                if not plan.get("plan_id"):
                    plan["plan_id"] = _uuid.uuid4().hex[:8]
                plan["skill"] = action.get("skill", "")
                plan["params"] = action.get("params") or {}
                session_mgr.store_plan(task_id, plan)
            response["action"] = {"type": "plan", "plan": plan}

        elif atype == "clarify":
            response["action"] = {"type": "clarify"}

    plan_for_msg = response.get("action", {}) or {}
    plan_for_msg = plan_for_msg.get("plan") if isinstance(plan_for_msg, dict) else None
    session_mgr.add_chat_message(task_id, "assistant", reply, plan=plan_for_msg)

    response["reply"] = reply
    return response


@app.post("/api/followup/plan/approve")
async def followup_plan_approve(body: dict):
    task_id = body.get("session_id") or body.get("task_id") or ""
    plan_id = body.get("plan_id", "")
    approved = body.get("approved", False)

    if not task_id or not plan_id:
        return JSONResponse({"error": "Missing session_id or plan_id"}, status_code=400)

    plan = session_mgr.get_plan(task_id, plan_id)
    if not plan:
        return JSONResponse({"error": "Plan not found"}, status_code=404)

    if not approved:
        session_mgr.remove_plan(task_id, plan_id)
        session_mgr.add_chat_message(task_id, "assistant", "Plan cancelled.")
        return {"approved": False, "message": "Plan cancelled"}

    session = session_mgr.get_or_create_session(task_id)
    ctx_dict = _build_ctx_dict(session)
    skill_id = plan.get("skill", "")
    params = plan.get("params") or {}

    print(f"[PLAN] Executing skill={skill_id} | ctx output_path: {ctx_dict.get('output', {}).get('path', 'MISSING')}")
    result = _execute_skill(skill_id, params, ctx_dict, task_manager=tm, task_id=task_id)
    session_mgr.remove_plan(task_id, plan_id)
    print(f"[PLAN] Skill result: {result}")

    if result.get("success"):
        print(f"[PLAN] Session updated: v{result['new_version']} → {result['new_file_path']}")
        session_mgr.update_context(task_id, {
            "output": {
                "path": result["new_file_path"],
                "filename": result["new_filename"],
                "type": ".xlsx",
                "size": result.get("file_size", 0),
                "key_data": result.get("changes_summary", ""),
            },
            "current_version": result["new_version"],
        })
        session_mgr.add_version(task_id, {
            "version": result["new_version"],
            "filename": result["new_filename"],
            "path": result["new_file_path"],
            "size": result.get("file_size", 0),
            "change": result.get("changes_summary", ""),
        })
        msg = f"✅ {result['changes_summary']} (v{result['new_version']})"
    else:
        msg = f"❌ {result.get('error', 'Execution failed')}"

    session_mgr.add_chat_message(task_id, "assistant", msg)
    return {"approved": True, "result": result}


@app.get("/api/followup/context")
async def followup_context_get(session_id: str = "default"):
    session = session_mgr.get_or_create_session(session_id)
    return {
        "status": session.context.status,
        "current_version": session.context.current_version,
        "output_file": session.context.output.get("filename") if isinstance(session.context.output, dict) else None,
        "versions": session.versions,
        "chat_history": session.chat_history[-50:],
    }


@app.get("/api/followup/context/{task_id}")
async def followup_context_task(task_id: str):
    session = session_mgr.get_or_create_session(task_id)
    return {
        "status": session.context.status,
        "current_version": session.context.current_version,
        "output": session.context.output if isinstance(session.context.output, dict) else {},
        "versions": session.versions,
        "chat_history": session.chat_history[-50:],
    }


@app.post("/api/followup/execute")
async def followup_execute(body: dict):
    task_id = body.get("session_id") or body.get("task_id") or ""
    skill_id = body.get("skill", "")
    params = body.get("params") or {}

    session = session_mgr.get_or_create_session(task_id)
    ctx_dict = _build_ctx_dict(session)
    result = _execute_skill(skill_id, params, ctx_dict, task_manager=tm, task_id=task_id)
    return {"success": result.get("success", False), "result": result}


@app.get("/api/download/version/{task_id}/{version}")
async def download_version(task_id: str, version: int):
    session = session_mgr.get_or_create_session(task_id)
    for v in session.versions:
        if v.get("version") == version:
            path = v.get("path", "")
            if path and os.path.exists(path):
                return FileResponse(
                    path,
                    filename=v.get("filename", f"output_v{version}.xlsx"),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
    return JSONResponse({"error": "Version not found"}, status_code=404)


# ── Debug ─────────────────────────────────────────────────────────

@app.get("/api/debug/session/{task_id}")
async def debug_session(task_id: str):
    _sync_session_from_task(task_id)
    session = session_mgr.get_or_create_session(task_id)
    task = tm.get_task(task_id)
    return {
        "session_output": session.context.output,
        "session_version": session.context.current_version,
        "session_status": session.context.status,
        "session_versions_count": len(session.versions),
        "task_output_path": task.output_path if task else None,
        "task_status": task.status if task else None,
        "file_exists": os.path.exists(task.output_path) if task and task.output_path else False,
    }


# ── Serve frontend ───────────────────────────────────────────────

_STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
_DIST_DIR = os.path.join(_STATIC_DIR, "dist")


@app.get("/")
async def root():
    # Prefer Vite build (client/build → static/dist) if present
    dist_index = os.path.join(_DIST_DIR, "index.html")
    if os.path.exists(dist_index):
        with open(dist_index, "r", encoding="utf-8") as f:
            return HTMLResponse(f.read())
    # Fallback to legacy static
    index_path = os.path.join(_STATIC_DIR, "index.html")
    with open(index_path, "r", encoding="utf-8") as f:
        return HTMLResponse(f.read())


# Mount Vite dist assets (if built)
_DIST_ASSETS_DIR = os.path.join(_DIST_DIR, "assets")
if os.path.isdir(_DIST_ASSETS_DIR):
    app.mount("/assets", StaticFiles(directory=_DIST_ASSETS_DIR), name="assets")
if os.path.isdir(_DIST_DIR):
    app.mount("/dist", StaticFiles(directory=_DIST_DIR), name="dist")

app.mount("/static", StaticFiles(directory=_STATIC_DIR), name="static")


# ─────────────────── Analytics page ───────────────────
from fastapi import Depends as _Depends
from auth import require_admin

@app.get("/analyze-of-documents", response_class=HTMLResponse)
async def analyze_page(_user: str = _Depends(require_admin)):
    """Render the analytics dashboard HTML."""
    page_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "analyze.html")
    with open(page_path, "r", encoding="utf-8") as f:
        return HTMLResponse(f.read())

@app.get("/api/analytics/overview")
async def analytics_overview(_user: str = _Depends(require_admin)):
    from database import SessionLocal
    from models import Run, Item, Correction, CorrectionUpload
    from sqlalchemy import func as _func
    try:
        with SessionLocal() as s:
            total_runs = s.query(_func.count(Run.id)).scalar() or 0
            total_items = s.query(_func.count(Item.id)).scalar() or 0
            total_uploads = s.query(_func.count(CorrectionUpload.id)).scalar() or 0
            total_corrections = s.query(_func.count(Correction.id)).scalar() or 0
            actually_changed = s.query(_func.count(Correction.id)).filter(Correction.was_changed == True).scalar() or 0
            in_app_edits = s.query(_func.count(Correction.id)).filter(Correction.corrected_filename == "in-app edit").scalar() or 0
            versions = s.query(
                Run.prompt_version,
                _func.count(Run.id).label("runs"),
                _func.sum(Run.items_count).label("items"),
            ).group_by(Run.prompt_version).order_by(_func.max(Run.created_at).desc()).all()
            return {
                "total_runs": total_runs,
                "total_items": total_items,
                "total_uploads": total_uploads,
                "total_corrections": total_corrections,
                "actually_changed": actually_changed,
                "in_app_edits": in_app_edits,
                "versions": [
                    {"prompt_version": v[0], "runs": v[1], "items": int(v[2]) if v[2] else 0}
                    for v in versions
                ],
                "openai_available": bool(os.environ.get("OPENAI_API_KEY", "").strip()),
            }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"DB error: {e}")

@app.get("/api/analytics/corrections")
async def analytics_corrections(
    limit: int = 20,
    offset: int = 0,
    was_changed_only: bool = False,
    embedding_status: str | None = None,
    tnved_prefix: str | None = None,
    search: str | None = None,
    _user: str = _Depends(require_admin),
):
    """List corrections with filters and pagination (admin-only, B.4).

    Query params:
        limit: 1..100 (default 20)
        offset: >=0 (default 0)
        was_changed_only: bool (default false)
        embedding_status: pending|synced|superseded|failed (default: all)
        tnved_prefix: str — match start of igor_code OR code_agent (e.g. "33", "6202")
        search: str — ILIKE substring in item_name

    Returns:
        {total, filtered_total, limit, offset, items: [...]}
    """
    if limit < 1 or limit > 100:
        raise HTTPException(status_code=400, detail="limit must be 1..100")
    if offset < 0:
        raise HTTPException(status_code=400, detail="offset must be >= 0")

    from database import SessionLocal
    from models import Correction
    from sqlalchemy import func as _func, or_ as _or
    try:
        with SessionLocal() as s:
            total = s.query(_func.count(Correction.id)).scalar() or 0

            q = s.query(Correction)

            if was_changed_only:
                q = q.filter(Correction.was_changed == True)  # noqa: E712

            if embedding_status:
                if embedding_status not in {"pending", "synced", "superseded", "failed", "skipped"}:
                    raise HTTPException(status_code=400, detail="invalid embedding_status")
                q = q.filter(Correction.embedding_status == embedding_status)

            if tnved_prefix:
                pattern = tnved_prefix + "%"
                q = q.filter(_or(
                    Correction.igor_code.like(pattern),
                    Correction.code_agent.like(pattern),
                ))

            if search:
                q = q.filter(Correction.item_name.ilike("%" + search + "%"))

            filtered_total = q.count()

            rows = (
                q.order_by(Correction.id.desc())
                .offset(offset)
                .limit(limit)
                .all()
            )

            return {
                "total": total,
                "filtered_total": filtered_total,
                "limit": limit,
                "offset": offset,
                "items": [
                    {
                        "id": c.id,
                        "item_id": c.item_id,
                        "run_id": c.run_id,
                        "corrected_at": c.corrected_at.isoformat() if c.corrected_at else None,
                        "item_name": c.item_name,
                        "item_url": c.item_url,
                        "code_agent": c.code_agent,
                        "igor_code": c.igor_code,
                        "cls_code": c.cls_code,
                        "ver_code": c.ver_code,
                        "dec_code": c.dec_code,
                        "agent_color": c.agent_color,
                        "was_changed": bool(c.was_changed),
                        "embedding_status": c.embedding_status,
                    }
                    for c in rows
                ],
            }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"DB error: {e}")


@app.get("/api/analytics/runs")
async def analytics_runs(limit: int = 50, _user: str = _Depends(require_admin)):
    from database import SessionLocal
    from models import Run, Correction
    from sqlalchemy import func as _func
    try:
        with SessionLocal() as s:
            correction_counts = dict(
                s.query(Correction.run_id, _func.count(Correction.id))
                 .group_by(Correction.run_id).all()
            )
            change_counts = dict(
                s.query(Correction.run_id, _func.count(Correction.id))
                 .filter(Correction.was_changed == True)
                 .group_by(Correction.run_id).all()
            )
            runs = s.query(Run).order_by(Run.id.desc()).limit(limit).all()
            return {
                "runs": [
                    {
                        "id": r.id,
                        "source_filename": r.source_filename,
                        "items_count": r.items_count,
                        "code_base": r.code_base,
                        "prompt_version": r.prompt_version,
                        "status": r.status,
                        "created_at": r.created_at.isoformat() if r.created_at else None,
                        "corrections_total": correction_counts.get(r.id, 0),
                        "corrections_changed": change_counts.get(r.id, 0),
                    }
                    for r in runs
                ]
            }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"DB error: {e}")

@app.get("/api/analytics/patterns")
async def analytics_patterns(min_count: int = 2, _user: str = _Depends(require_admin)):
    from database import SessionLocal
    from models import Item, Correction
    from sqlalchemy import func as _func
    try:
        with SessionLocal() as s:
            rows = (
                s.query(
                    Item.agent_code,
                    Correction.igor_code,
                    _func.count(Correction.id).label("count"),
                )
                .join(Correction, Correction.item_id == Item.id)
                .filter(Correction.was_changed == True)
                .group_by(Item.agent_code, Correction.igor_code)
                .having(_func.count(Correction.id) >= min_count)
                .order_by(_func.count(Correction.id).desc())
                .limit(50)
                .all()
            )
            return {
                "patterns": [
                    {"agent_code": r[0], "igor_code": r[1], "count": r[2]}
                    for r in rows
                ]
            }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"DB error: {e}")

@app.post("/api/analytics/generate-report")
async def generate_analytics_report(_user: str = _Depends(require_admin)):
    from database import SessionLocal
    from models import Item, Correction, AnalysisReport, Run
    from sqlalchemy import func as _func
    from collections import defaultdict

    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise HTTPException(status_code=400, detail="OPENAI_API_KEY not set in environment")

    try:
        with SessionLocal() as s:
            corrections = (
                s.query(Correction, Item, Run)
                 .join(Item, Correction.item_id == Item.id)
                 .join(Run, Item.run_id == Run.id)
                 .filter(Correction.was_changed == True)
                 .order_by(Correction.id.desc())
                 .limit(500)
                 .all()
            )
            if not corrections:
                raise HTTPException(status_code=400, detail="No corrections to analyze yet")

            patterns_dict = defaultdict(list)
            for c, item, run in corrections:
                key = (item.agent_code or "?", c.igor_code or "?")
                patterns_dict[key].append({
                    "shipment_id": item.shipment_id,
                    "product_name": item.product_name,
                    "product_brand": item.product_brand,
                    "agent_reasoning": (item.phase3_data or {}).get("reasoning", "") if isinstance(item.phase3_data, dict) else "",
                    "agent_confidence": item.agent_confidence,
                    "prompt_version": run.prompt_version,
                })

            patterns_sorted = sorted(patterns_dict.items(), key=lambda x: -len(x[1]))
            patterns_text = []
            for (agent_code, igor_code), examples in patterns_sorted[:30]:
                patterns_text.append(f"\n### Pattern: {agent_code} → {igor_code} ({len(examples)} cases)")
                for ex in examples[:5]:
                    patterns_text.append(f"- {ex['product_name']} | brand={ex['product_brand']} | conf={ex['agent_confidence']} | reasoning: {ex['agent_reasoning'][:300]}")
            patterns_str = "\n".join(patterns_text)
            covered_versions = list(set(c[2].prompt_version for c in corrections if c[2].prompt_version))

        from openai import OpenAI as _OpenAI
        oai_client = _OpenAI(api_key=api_key)

        system_prompt = """You are an expert in US HTS customs classification. You analyze the edits that the declarant makes after the AI classifier runs. Your task:

1. Find systematic patterns in the edits (where the AI makes the same kind of mistake)
2. Understand WHY the declarant edits — which product attribute the AI missed
3. Formulate concrete rules to add to the classifier prompt

Response format — Markdown:

## Main patterns
Top 5 patterns in the format:
### Pattern N: <short description>
- **Change:** `<agent_code>` → `<igor_code>` (X cases)
- **What the AI missed:** ...
- **Proposed rule for the prompt:**
  > <rule text, ready to paste into classify.txt>
- **Questions for the declarant to confirm:** ...

## Anomalies and one-offs
Briefly: what is not a pattern but is interesting

## Recommendations
3-5 concrete steps to improve the system"""

        user_prompt = f"""Here are the collected edits from the declarant (total {len(corrections)} edits, prompt versions: {', '.join(covered_versions)}):

{patterns_str}

Analyze and produce a Markdown report in the described format."""

        completion = oai_client.chat.completions.create(
            model="gpt-5.5",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        report_md = completion.choices[0].message.content

        with SessionLocal() as s:
            from models import AnalysisReport as _AR
            report = _AR(
                corrections_analyzed=len(corrections),
                report_md=report_md,
                llm_model="gpt-5.5",
                prompt_versions_covered=covered_versions,
            )
            s.add(report)
            s.commit()
            report_id = report.id

        return {
            "report_id": report_id,
            "report_md": report_md,
            "corrections_analyzed": len(corrections),
            "model": "gpt-5.5",
        }

    except HTTPException:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Analysis failed: {e}")

@app.get("/api/analytics/reports")
async def list_reports(_user: str = _Depends(require_admin)):
    from database import SessionLocal
    from models import AnalysisReport
    try:
        with SessionLocal() as s:
            reports = s.query(AnalysisReport).order_by(AnalysisReport.id.desc()).limit(20).all()
            return {
                "reports": [
                    {
                        "id": r.id,
                        "created_at": r.created_at.isoformat() if r.created_at else None,
                        "corrections_analyzed": r.corrections_analyzed,
                        "llm_model": r.llm_model,
                    }
                    for r in reports
                ]
            }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"DB error: {e}")

@app.get("/api/analytics/reports/{report_id}")
async def get_report(report_id: int, _user: str = _Depends(require_admin)):
    from database import SessionLocal
    from models import AnalysisReport
    try:
        with SessionLocal() as s:
            r = s.get(AnalysisReport, report_id)
            if not r:
                raise HTTPException(status_code=404, detail="Report not found")
            return {
                "id": r.id,
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "corrections_analyzed": r.corrections_analyzed,
                "report_md": r.report_md,
                "llm_model": r.llm_model,
                "prompt_versions_covered": r.prompt_versions_covered,
            }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"DB error: {e}")

# ─────────────────── Expert Feedback ───────────────────

@app.post("/api/feedback")
async def create_feedback(
    note: str = Form(...),
    files: list[UploadFile] = File(default=[]),
):
    from database import SessionLocal
    from models import ExpertFeedback, ExpertFeedbackFile
    content_list = []
    for f in files:
        data = await f.read()
        if len(data) > 20 * 1024 * 1024:
            raise HTTPException(status_code=413, detail=f"File {f.filename} exceeds 20 MB limit")
        content_list.append((f.filename or "file", data))
    with SessionLocal() as s:
        fb = ExpertFeedback(note=note.strip())
        s.add(fb)
        s.flush()
        for fname, fdata in content_list:
            s.add(ExpertFeedbackFile(
                feedback_id=fb.id,
                filename=fname,
                file_data=fdata,
                file_size=len(fdata),
            ))
        s.commit()
        return {"id": fb.id, "created_at": fb.created_at.isoformat() if fb.created_at else None}


@app.get("/api/feedback")
async def list_feedback():
    from database import SessionLocal
    from models import ExpertFeedback, ExpertFeedbackFile
    with SessionLocal() as s:
        items = s.query(ExpertFeedback).order_by(ExpertFeedback.id.desc()).all()
        result = []
        for fb in items:
            files_info = [
                {"id": f.id, "filename": f.filename, "file_size": f.file_size}
                for f in s.query(ExpertFeedbackFile).filter_by(feedback_id=fb.id).all()
            ]
            result.append({
                "id": fb.id,
                "note": fb.note,
                "created_at": fb.created_at.isoformat() if fb.created_at else None,
                "files": files_info,
            })
    return result


@app.delete("/api/feedback/{feedback_id}")
async def delete_feedback(feedback_id: int):
    from database import SessionLocal
    from models import ExpertFeedback
    with SessionLocal() as s:
        fb = s.query(ExpertFeedback).filter_by(id=feedback_id).first()
        if not fb:
            raise HTTPException(status_code=404, detail="Not found")
        s.delete(fb)
        s.commit()
    return {"deleted": feedback_id}


@app.get("/api/feedback/{feedback_id}/files/{file_id}")
async def download_feedback_file(
    feedback_id: int,
    file_id: int,
):
    from database import SessionLocal
    from models import ExpertFeedbackFile
    from fastapi.responses import StreamingResponse
    import io as _io
    with SessionLocal() as s:
        f = s.query(ExpertFeedbackFile).filter_by(id=file_id, feedback_id=feedback_id).first()
        if not f:
            raise HTTPException(status_code=404, detail="Not found")
        return StreamingResponse(
            _io.BytesIO(f.file_data),
            media_type="application/octet-stream",
            headers={"Content-Disposition": f'attachment; filename="{f.filename}"'},
        )


def upsert_accuracy_snapshot(s, run_id: int) -> None:
    """Recalculate accuracy for a run from items+corrections and upsert into accuracy_snapshots.
    snapshot_date is set once from run.created_at and never overwritten on subsequent calls."""
    from models import Run, Item, Correction, AccuracySnapshot
    s.flush()
    run = s.get(Run, run_id)
    if not run:
        return
    items = s.query(Item).filter_by(run_id=run_id).all()
    green_items = [it for it in items if it.agent_color == "green"]
    yellow_items = [it for it in items if it.agent_color == "yellow"]
    green_ids = {it.id for it in green_items}
    yellow_ids = {it.id for it in yellow_items}
    corr = s.query(Correction).filter_by(run_id=run_id, was_changed=True).all()
    green_changed = len({c.item_id for c in corr if c.item_id in green_ids})
    yellow_changed = len({c.item_id for c in corr if c.item_id in yellow_ids})
    total_items = len(green_items) + len(yellow_items)
    total_changed = green_changed + yellow_changed
    accuracy = round(100 * (total_items - total_changed) / total_items, 1) if total_items else None

    snap = s.query(AccuracySnapshot).filter_by(run_id=run_id).first()
    if snap is None:
        snap = AccuracySnapshot(
            run_id=run_id,
            snapshot_date=run.created_at,
            filename=run.source_filename,
            is_manual=False,
        )
        s.add(snap)
    snap.filename = run.source_filename
    snap.total_items = total_items
    snap.green_count = len(green_items)
    snap.green_changed = green_changed
    snap.yellow_count = len(yellow_items)
    snap.yellow_changed = yellow_changed
    snap.accuracy_pct = accuracy


@app.get("/api/analytics/learning-curve")
async def learning_curve(days: int = Query(30, ge=1, le=365)):
    """Accuracy snapshots for the last N days. No auth — readable from main page."""
    from datetime import datetime, timedelta
    from database import SessionLocal
    from models import AccuracySnapshot
    with SessionLocal() as s:
        cutoff = datetime.utcnow() - timedelta(days=days)
        snaps = (
            s.query(AccuracySnapshot)
             .filter(AccuracySnapshot.snapshot_date >= cutoff)
             .order_by(AccuracySnapshot.snapshot_date.asc(), AccuracySnapshot.run_id.asc())
             .all()
        )
        return {
            "points": [
                {
                    "run_id": p.run_id,
                    "snapshot_date": p.snapshot_date.isoformat() if p.snapshot_date else None,
                    "filename": p.filename,
                    "total_items": p.total_items,
                    "green_count": p.green_count,
                    "green_changed": p.green_changed,
                    "yellow_count": p.yellow_count,
                    "yellow_changed": p.yellow_changed,
                    "accuracy_pct": p.accuracy_pct,
                }
                for p in snaps
            ]
        }


@app.get("/api/analytics/run/{run_id}/stats")
async def run_stats(run_id: int):
    """Single-run correction stats. No auth — readable from main page."""
    from database import SessionLocal
    from models import Run, Item, Correction
    with SessionLocal() as s:
        run = s.query(Run).filter_by(id=run_id).first()
        if not run:
            raise HTTPException(status_code=404, detail="Run not found")
        items = s.query(Item).filter_by(run_id=run.id).all()
        green_items = [it for it in items if it.agent_color == "green"]
        yellow_items = [it for it in items if it.agent_color == "yellow"]
        green_ids = {it.id for it in green_items}
        yellow_ids = {it.id for it in yellow_items}
        corrections = s.query(Correction).filter_by(run_id=run.id, was_changed=True).all()
        green_changed = sum(1 for c in corrections if c.item_id in green_ids)
        yellow_changed = sum(1 for c in corrections if c.item_id in yellow_ids)
        return {
            "run_id": run.id,
            "created_at": run.created_at.isoformat() if run.created_at else None,
            "filename": run.source_filename,
            "items_count": run.items_count,
            "green_count": len(green_items),
            "yellow_count": len(yellow_items),
            "green_changed": green_changed,
            "yellow_changed": yellow_changed,
            "green_error_pct": round(100 * green_changed / len(green_items), 1) if green_items else None,
            "yellow_error_pct": round(100 * yellow_changed / len(yellow_items), 1) if yellow_items else None,
        }


@app.get("/api/analytics/download-all")
async def download_all_data(_user: str = _Depends(require_admin)):
    import csv
    import io
    import zipfile
    import tempfile
    from database import SessionLocal
    from models import Run, Item, Correction, CorrectionUpload, AnalysisReport
    try:
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".zip")
        with zipfile.ZipFile(tmp.name, "w", zipfile.ZIP_DEFLATED) as zf:
            with SessionLocal() as s:
                runs_io = io.StringIO()
                writer = csv.writer(runs_io)
                writer.writerow(["id", "source_filename", "items_count", "code_base", "prompt_version", "status", "created_at"])
                for r in s.query(Run).order_by(Run.id).all():
                    writer.writerow([r.id, r.source_filename, r.items_count, r.code_base, r.prompt_version, r.status, r.created_at])
                zf.writestr("runs.csv", runs_io.getvalue())

                items_io = io.StringIO()
                writer = csv.writer(items_io)
                writer.writerow(["id", "run_id", "item_idx", "shipment_id", "product_name", "product_brand", "agent_code", "agent_confidence", "agent_color", "last_edited_at"])
                for i in s.query(Item).order_by(Item.id).all():
                    writer.writerow([i.id, i.run_id, i.item_idx, i.shipment_id, i.product_name, i.product_brand, i.agent_code, i.agent_confidence, i.agent_color, i.last_edited_at])
                zf.writestr("items.csv", items_io.getvalue())

                corr_io = io.StringIO()
                writer = csv.writer(corr_io)
                writer.writerow(["id", "item_id", "run_id", "upload_id", "igor_code", "was_changed", "corrected_filename", "corrected_at"])
                for c in s.query(Correction).order_by(Correction.id).all():
                    writer.writerow([c.id, c.item_id, c.run_id, c.upload_id, c.igor_code, c.was_changed, c.corrected_filename, c.corrected_at])
                zf.writestr("corrections.csv", corr_io.getvalue())

                up_io = io.StringIO()
                writer = csv.writer(up_io)
                writer.writerow(["id", "filename", "rows_total", "rows_matched", "rows_changed", "rows_unmatched", "uploaded_at"])
                for u in s.query(CorrectionUpload).order_by(CorrectionUpload.id).all():
                    writer.writerow([u.id, u.filename, u.rows_total, u.rows_matched, u.rows_changed, u.rows_unmatched, u.uploaded_at])
                zf.writestr("correction_uploads.csv", up_io.getvalue())

                rep_io = io.StringIO()
                writer = csv.writer(rep_io)
                writer.writerow(["id", "created_at", "corrections_analyzed", "llm_model"])
                for r in s.query(AnalysisReport).order_by(AnalysisReport.id).all():
                    writer.writerow([r.id, r.created_at, r.corrections_analyzed, r.llm_model])
                zf.writestr("analysis_reports.csv", rep_io.getvalue())

            # ─── Excel files: originals, edited, source inputs ───
            import openpyxl as _opx
            from openpyxl import Workbook as _Workbook
            import io as _io

            def _safe_name(s, max_len=80):
                if not s:
                    return "unknown"
                for c in '/\\:*?"<>|':
                    s = s.replace(c, "_")
                return s[:max_len]

            with SessionLocal() as s2:
                all_runs = s2.query(Run).order_by(Run.id).all()

                for run in all_runs:
                    base_name = _safe_name(run.source_filename or f"run_{run.id}", 60)
                    archive_name = f"run_{run.id}_{base_name}"
                    if not archive_name.endswith(".xlsx"):
                        archive_name += ".xlsx"

                    # 1. Original (Phase 5 output, untouched)
                    if run.original_output_path:
                        try:
                            if os.path.exists(run.original_output_path):
                                with open(run.original_output_path, "rb") as f:
                                    zf.writestr(f"originals/{archive_name}", f.read())
                        except Exception as _e:
                            print(f"[zip] originals run {run.id} failed: {_e}")

                    # 2. Edited (built on-the-fly from raw_data in DB)
                    try:
                        if run.headers:
                            _items = s2.query(Item).filter_by(run_id=run.id).order_by(Item.item_idx).all()
                            if _items:
                                wb = _Workbook()
                                ws = wb.active
                                ws.append(run.headers)
                                for it in _items:
                                    row = it.raw_data if it.raw_data else [None] * len(run.headers)
                                    ws.append(row)
                                buf = _io.BytesIO()
                                wb.save(buf)
                                wb.close()
                                zf.writestr(f"edited/{archive_name}", buf.getvalue())
                    except Exception as _e:
                        print(f"[zip] edited run {run.id} failed: {_e}")

                    # 3. Source input (raw uploaded file from Igor)
                    try:
                        uploads_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "uploads")
                        if os.path.isdir(uploads_dir) and run.source_filename:
                            for fn in os.listdir(uploads_dir):
                                if fn.endswith(run.source_filename):
                                    src_path = os.path.join(uploads_dir, fn)
                                    with open(src_path, "rb") as f:
                                        zf.writestr(f"source_inputs/{archive_name}", f.read())
                                    break
                    except Exception as _e:
                        print(f"[zip] source_inputs run {run.id} failed: {_e}")

                # 4. Manual correction uploads
                try:
                    corrections_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "corrections_uploads")
                    if os.path.isdir(corrections_dir):
                        for fn in os.listdir(corrections_dir):
                            if fn.endswith(".xlsx") or fn.endswith(".xlsm"):
                                full = os.path.join(corrections_dir, fn)
                                if os.path.isfile(full):
                                    with open(full, "rb") as f:
                                        zf.writestr(f"manual_corrections_uploaded/{fn}", f.read())
                except Exception as _e:
                    print(f"[zip] manual corrections failed: {_e}")

            # 5. Expert feedback notes + attachments
            try:
                from models import ExpertFeedback, ExpertFeedbackFile
                fb_io = io.StringIO()
                fb_writer = csv.writer(fb_io)
                fb_writer.writerow(["id", "created_at", "note"])
                with SessionLocal() as s_fb:
                    for fb in s_fb.query(ExpertFeedback).order_by(ExpertFeedback.id).all():
                        fb_writer.writerow([fb.id, fb.created_at, fb.note])
                        for ff in s_fb.query(ExpertFeedbackFile).filter_by(feedback_id=fb.id).all():
                            safe_fn = ff.filename.replace("/", "_").replace("\\", "_")
                            zf.writestr(f"expert_feedback/fb_{fb.id}_{safe_fn}", ff.file_data)
                zf.writestr("expert_feedback/_notes.csv", fb_io.getvalue())
            except Exception as _e:
                print(f"[zip] expert_feedback failed: {_e}")

            # 6. Group reliability observer
            try:
                from models import GroupReliability
                gr_io = io.StringIO()
                gr_writer = csv.writer(gr_io)
                gr_writer.writerow(["position", "code_base", "green_total", "green_changed",
                                    "survival_rate", "verdict", "sample_size", "updated_at"])
                with SessionLocal() as s_gr:
                    for gr in s_gr.query(GroupReliability).order_by(GroupReliability.position, GroupReliability.code_base).all():
                        gr_writer.writerow([gr.position, gr.code_base, gr.green_total, gr.green_changed,
                                            gr.survival_rate, gr.verdict, gr.sample_size, gr.updated_at])
                zf.writestr("group_reliability/observer.csv", gr_io.getvalue())
            except Exception as _e:
                print(f"[zip] group_reliability failed: {_e}")

        from datetime import datetime as _dt
        ts = _dt.now().strftime("%Y%m%d_%H%M%S")
        return FileResponse(tmp.name, filename=f"tnved_data_{ts}.zip", media_type="application/zip")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Export failed: {e}")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))
