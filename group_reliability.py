"""
group_reliability.py — теневой наблюдатель репутации товарных групп.

Только ЧИТАЕТ corrections/items/runs и ПИШЕТ в group_reliability.
НЕ влияет на agent_color, статусы, resolve, цвет в выдаче.

Вызывается автоматически после каждой загрузки корректировок Игоря.
"""
import logging
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.sql import func

from database import SessionLocal
from models import GroupReliability

logger = logging.getLogger(__name__)

SURVIVAL_THRESHOLD = 0.90   # ниже → 'hold' (если выборка достаточная)
MIN_SAMPLE = 10              # меньше → 'trust' (недостаточно данных для вердикта)


def recalculate_group_reliability(session=None) -> int:
    """
    Пересчитать репутацию всех товарных групп на основе corrections.

    Считает только не-superseded corrections с agent_color='green'.
    Группирует по (первые 4 цифры code_agent, code_base).
    Делает upsert в group_reliability.

    Возвращает количество обновлённых строк.
    """
    own_session = session is None
    if own_session:
        session = SessionLocal()

    try:
        rows = session.execute(text("""
            SELECT
                SUBSTRING(c.code_agent FROM 1 FOR 4)          AS position,
                COALESCE(r.code_base, 'unknown')               AS code_base,
                COUNT(*)                                        AS green_total,
                SUM(CASE WHEN c.was_changed THEN 1 ELSE 0 END) AS green_changed
            FROM corrections c
            JOIN runs r ON r.id = c.run_id
            WHERE c.agent_color = 'green'
              AND c.embedding_status != 'superseded'
              AND c.code_agent IS NOT NULL
              AND c.code_agent != ''
              AND LENGTH(c.code_agent) >= 4
            GROUP BY SUBSTRING(c.code_agent FROM 1 FOR 4), COALESCE(r.code_base, 'unknown')
        """)).mappings().all()

        if not rows:
            logger.info("[group_reliability] no green corrections found, nothing to upsert")
            return 0

        upserted = 0
        for row in rows:
            position = row["position"]
            code_base = row["code_base"]
            green_total = int(row["green_total"])
            green_changed = int(row["green_changed"])

            if green_total == 0:
                continue

            survival_rate = 1.0 - (green_changed / green_total)
            sample_size = green_total

            if survival_rate < SURVIVAL_THRESHOLD and sample_size >= MIN_SAMPLE:
                verdict = "hold"
            else:
                verdict = "trust"

            stmt = pg_insert(GroupReliability).values(
                position=position,
                code_base=code_base,
                green_total=green_total,
                green_changed=green_changed,
                survival_rate=survival_rate,
                verdict=verdict,
                sample_size=sample_size,
                updated_at=func.now(),
            ).on_conflict_do_update(
                constraint="uq_group_reliability_pos_cb",
                set_={
                    "green_total": green_total,
                    "green_changed": green_changed,
                    "survival_rate": survival_rate,
                    "verdict": verdict,
                    "sample_size": sample_size,
                    "updated_at": func.now(),
                },
            )
            session.execute(stmt)
            upserted += 1

        if own_session:
            session.commit()

        logger.info("[group_reliability] upserted %d groups", upserted)
        return upserted

    except Exception:
        if own_session:
            session.rollback()
        raise
    finally:
        if own_session:
            session.close()
