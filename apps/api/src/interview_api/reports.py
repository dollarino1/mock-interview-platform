"""Phase 1 bake-off report: voice latency and LLM cost per stack, from turn_latencies + llm_calls.

Run: uv run python -m interview_api.reports [--since 2026-12-07]
"""

import argparse
import asyncio
from datetime import date

from sqlalchemy import RowMapping, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from interview_api.settings import Settings

# One row per (stt, llm, tts) stack. Percentiles ignore NULLs (e.g. the greeting has no
# voice-to-voice). Cost is averaged over sessions that logged at least one LLM call.
_LATENCY_SQL = text("""
WITH turns AS (
    SELECT t.* FROM turn_latencies t
    JOIN interview_sessions s ON s.id = t.session_id
    WHERE s.created_at >= :since
),
stack_cost AS (
    SELECT st.stt, st.llm, st.tts, avg(c.cost) AS cost_per_session
    FROM (SELECT DISTINCT session_id, stt, llm, tts FROM turns) st
    JOIN (SELECT session_id, sum(cost_usd) AS cost FROM llm_calls GROUP BY session_id) c
      USING (session_id)
    GROUP BY st.stt, st.llm, st.tts
)
SELECT
    t.stt, t.llm, t.tts,
    count(DISTINCT t.session_id)                                     AS sessions,
    count(t.voice_to_voice_ms)                                       AS turns,
    percentile_cont(0.5) WITHIN GROUP (ORDER BY t.voice_to_voice_ms) AS v2v_p50,
    percentile_cont(0.9) WITHIN GROUP (ORDER BY t.voice_to_voice_ms) AS v2v_p90,
    percentile_cont(0.5) WITHIN GROUP (ORDER BY t.end_of_turn_ms)    AS eot_p50,
    percentile_cont(0.5) WITHIN GROUP (ORDER BY t.transcription_ms)  AS stt_p50,
    percentile_cont(0.5) WITHIN GROUP (ORDER BY t.llm_ttft_ms)       AS ttft_p50,
    percentile_cont(0.5) WITHIN GROUP (ORDER BY t.tts_ttfb_ms)       AS ttfb_p50,
    avg(t.interrupted::int)                                          AS interrupted,
    sc.cost_per_session
FROM turns t
LEFT JOIN stack_cost sc USING (stt, llm, tts)
GROUP BY t.stt, t.llm, t.tts, sc.cost_per_session
ORDER BY v2v_p50 NULLS LAST
""")

_COLUMNS = [
    ("stack", 48),
    ("sess", 5),
    ("turns", 6),
    ("v2v p50", 8),
    ("v2v p90", 8),
    ("eot", 6),
    ("stt", 6),
    ("ttft", 6),
    ("ttfb", 6),
    ("intr%", 6),
    ("$/sess", 8),
]


def _ms(v: float | None) -> str:
    return "-" if v is None else f"{v:.0f}"


async def stack_rows(engine: AsyncEngine, since: date) -> list[RowMapping]:
    async with engine.connect() as conn:
        return list((await conn.execute(_LATENCY_SQL, {"since": since})).mappings().all())


async def _report(since: date) -> None:
    engine = create_async_engine(Settings().database_url)
    try:
        rows = await stack_rows(engine, since)
    finally:
        await engine.dispose()

    print("  ".join(name.ljust(width) for name, width in _COLUMNS))
    for r in rows:
        cost = r["cost_per_session"]
        cells = [
            f"{r['stt']} | {r['llm']} | {r['tts']}",
            str(r["sessions"]),
            str(r["turns"]),
            _ms(r["v2v_p50"]),
            _ms(r["v2v_p90"]),
            _ms(r["eot_p50"]),
            _ms(r["stt_p50"]),
            _ms(r["ttft_p50"]),
            _ms(r["ttfb_p50"]),
            f"{100 * r['interrupted']:.0f}",
            "-" if cost is None else f"{float(cost):.4f}",
        ]
        print("  ".join(c.ljust(w) for c, (_, w) in zip(cells, _COLUMNS, strict=True)))
    if not rows:
        print("(no turns recorded yet)")
    print(
        "\nms columns: v2v = end of candidate speech -> Kai audio; target p50 <= 1500 over 50 turns"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--since", type=date.fromisoformat, default=date(2000, 1, 1))
    asyncio.run(_report(parser.parse_args().since))


if __name__ == "__main__":
    main()
