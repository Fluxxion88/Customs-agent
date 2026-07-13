import json
import os

from database import SessionLocal
from models import Run, Item, Correction, CorrectionUpload
from column_detector import FIELD_ORDER_NUM, FIELD_URL


def _safe_str(v):
    if v is None:
        return None
    s = str(v).strip()
    return s if s else None


def _json_safe(obj):
    """Гарантированно сериализуемый JSON-объект (без datetime, custom classes etc.)"""
    if obj is None:
        return None
    return json.loads(json.dumps(obj, default=str, ensure_ascii=False))


def persist_run(
    input_path: str,
    items_count: int,
    prompt_version_str: str,
    code_base: str,
    raw_rows: list,
    fmt,
    row_dicts: list,
    site_data: list,
    phase3_results: list,
    phase4_results: list,
    arbiter_results: dict,
    row_statuses: list,
    output_rows: "list[list] | None" = None,
    output_headers: "list[str] | None" = None,
    original_output_path: "str | None" = None,
    sort_order: "list[int] | None" = None,
) -> "int | None":
    """Записать прогон + все items одной транзакцией. Вернуть run.id или None при ошибке."""
    # Read source file bytes for BLOB storage (non-blocking — if file unreadable, skip)
    _source_bytes: bytes | None = None
    try:
        with open(input_path, "rb") as _fh:
            _source_bytes = _fh.read()
        if len(_source_bytes) > 50 * 1024 * 1024:
            print(f"[db_writer] Source file too large ({len(_source_bytes)} bytes), skipping BLOB")
            _source_bytes = None
    except Exception as _e:
        print(f"[db_writer] Could not read source file for BLOB: {_e}")

    session = SessionLocal()
    try:
        run = Run(
            source_filename=os.path.basename(input_path),
            items_count=items_count,
            prompt_version=prompt_version_str,
            code_base=code_base,
            status="completed",
            headers=_json_safe(output_headers),
            original_output_path=original_output_path,
            original_xlsx_data=_source_bytes,
            original_xlsx_size=len(_source_bytes) if _source_bytes else None,
        )
        session.add(run)
        session.flush()

        color_map = {"verified": "green", "flagged": "yellow"}

        db_items = []
        for i in range(items_count):
            meta_i = sort_order[i] if (sort_order and i < len(sort_order)) else i
            row = raw_rows[meta_i]
            rd = row_dicts[meta_i]

            shipment_id = _safe_str(fmt.extract(row, FIELD_ORDER_NUM))
            site_url = _safe_str(fmt.extract(row, FIELD_URL))

            product_name = (
                rd.get("name_ru")
                or rd.get("name_en")
                or ""
            ) or None

            product_attrs = {k: v for k, v in rd.items() if v}

            site_summary = ""
            sd = site_data[meta_i] if meta_i < len(site_data) else None
            if sd is not None:
                try:
                    site_summary = sd.get_summary_for_llm()
                except Exception:
                    site_summary = ""

            p3 = phase3_results[meta_i] if meta_i < len(phase3_results) else {}
            p4 = phase4_results[meta_i] if meta_i < len(phase4_results) else {}
            arb = arbiter_results.get(meta_i)

            rs = row_statuses[meta_i] if meta_i < len(row_statuses) else {}
            agent_color = color_map.get(rs.get("status", ""), None)

            raw_data_row = None
            if output_rows is not None and i < len(output_rows):
                raw_data_row = _json_safe(output_rows[i])

            db_items.append(Item(
                run_id=run.id,
                item_idx=i,
                shipment_id=shipment_id,
                product_name=_safe_str(product_name),
                product_brand=_safe_str(rd.get("brand")),
                product_attrs=_json_safe(product_attrs),
                site_url=site_url,
                site_summary=site_summary or None,
                agent_code=_safe_str(p3.get("code")),
                agent_confidence=p3.get("confidence") or "unknown",
                agent_color=agent_color,
                phase3_data=_json_safe(p3),
                phase4_data=_json_safe(p4),
                phase45_used=arb is not None,
                phase45_data=_json_safe(arb),
                raw_data=raw_data_row,
            ))

        session.add_all(db_items)
        session.commit()
        return run.id

    except Exception as e:
        session.rollback()
        print(f"[db_writer] persist_run failed: {e}")
        return None
    finally:
        session.close()


def record_corrections_upload(
    filename: str,
    saved_path: str,
    rows: list,
    xlsx_data: "bytes | None" = None,
) -> dict:
    """Для каждой строки находит последний Item с таким shipment_id,
    создаёт Correction. Возвращает stats."""
    from pipeline_runner import normalize_code  # local import to avoid circular

    session = SessionLocal()
    try:
        upload = CorrectionUpload(
            filename=filename,
            saved_path=saved_path,
            rows_total=len(rows),
            xlsx_data=xlsx_data,
            xlsx_size=len(xlsx_data) if xlsx_data else None,
        )
        session.add(upload)
        session.flush()

        matched = 0
        changed = 0
        unmatched = 0
        unmatched_ids = []
        corrections = []

        from collections import defaultdict

        def _norm_name(s):
            return " ".join(str(s or "").lower().split())

        def _norm_url(s):
            return str(s or "").strip().rstrip("/").lower()

        # Индекс Item-ов по (shipment_id, normalized_url). Грузим один раз все Item
        # с встречающимися shipment_id, сортируем по id убыв. (свежий прогон — первым).
        items_by_key = defaultdict(list)
        items_by_ship = defaultdict(list)
        all_ship_ids = {r.get("shipment_id") for r in rows if r.get("shipment_id")}
        if all_ship_ids:
            db_items_all = (
                session.query(Item)
                .filter(Item.shipment_id.in_(all_ship_ids))
                .order_by(Item.id.desc())
                .all()
            )
            for it in db_items_all:
                items_by_key[(it.shipment_id, _norm_url(it.site_url))].append(it)
                items_by_ship[it.shipment_id].append(it)

        used_item_ids = set()

        for r in rows:
            ship_id = r.get("shipment_id")
            if not ship_id:
                unmatched += 1
                unmatched_ids.append(f"row_{r.get('row_idx', '?')}_no_shipment_id")
                continue

            target_name = _norm_name(r.get("name"))
            url_norm = _norm_url(r.get("url"))

            # 1. Кандидаты по (shipment_id + url), не использованные
            candidates = [it for it in items_by_key.get((ship_id, url_norm), [])
                          if it.id not in used_item_ids]

            # 2. Если url не дал кандидатов — fallback на (shipment_id) целиком
            if not candidates:
                candidates = [it for it in items_by_ship.get(ship_id, [])
                              if it.id not in used_item_ids]

            item = None
            if candidates:
                # 3. Среди кандидатов — точное совпадение по наименованию, иначе первый свободный
                if target_name:
                    for it in candidates:
                        if _norm_name(it.product_name) == target_name:
                            item = it
                            break
                if item is None:
                    item = candidates[0]

            if item is None:
                unmatched += 1
                unmatched_ids.append(ship_id)
                continue

            used_item_ids.add(item.id)

            agent_norm = normalize_code(item.agent_code)
            igor_norm = normalize_code(r.get("igor_code"))
            was_changed = (agent_norm != igor_norm) and bool(igor_norm)

            # Supersede предыдущие правки этого item (Б.1.1)
            session.query(Correction).filter(
                Correction.item_id == item.id,
                Correction.embedding_status.in_(["pending", "synced", "failed"])
            ).update(
                {"embedding_status": "superseded"},
                synchronize_session=False,
            )

            # Денорм поля для RAG (Б.1)
            _phase3 = item.phase3_data if isinstance(item.phase3_data, dict) else {}
            _phase4 = item.phase4_data if isinstance(item.phase4_data, dict) else {}
            _phase45 = item.phase45_data if isinstance(item.phase45_data, dict) else {}
            _dec_code = _phase45.get("code") if item.phase45_used else None

            corrections.append(Correction(
                item_id=item.id,
                run_id=item.run_id,
                upload_id=upload.id,
                igor_code=igor_norm or agent_norm,
                was_changed=was_changed,
                corrected_filename=filename,
                code_agent=item.agent_code,
                item_name=item.product_name,
                item_url=item.site_url,
                cls_code=_phase3.get("code"),
                ver_code=_phase4.get("verify_code"),
                dec_code=_dec_code,
                agent_color=item.agent_color,
                embedding_status="pending",
            ))
            matched += 1
            if was_changed:
                changed += 1

        session.add_all(corrections)

        upload.rows_matched = matched
        upload.rows_changed = changed
        upload.rows_unmatched = unmatched
        upload.notes = json.dumps(
            {"unmatched": unmatched_ids[:200]}, ensure_ascii=False
        )

        session.commit()

        # Shadow observer: пересчитать репутацию групп (пишет только в group_reliability)
        try:
            from group_reliability import recalculate_group_reliability
            n = recalculate_group_reliability()
            print(f"[db_writer] group_reliability recalculated: {n} groups upserted")
        except Exception as _gr_err:
            print(f"[db_writer] group_reliability recalc failed (non-fatal): {_gr_err}")

        return {
            "upload_id": upload.id,
            "rows_total": len(rows),
            "matched": matched,
            "changed": changed,
            "unmatched": unmatched,
            "unmatched_sample": unmatched_ids[:20],
        }

    except Exception as e:
        session.rollback()
        print(f"[db_writer] record_corrections_upload failed: {e}")
        raise
    finally:
        session.close()
