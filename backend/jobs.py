"""Weekly e-mails, phone alerts and tidying up, outside the website's process.

    python -m backend.jobs        run them here, until stopped

FIN_AI_JOBS in backend/.env says where they run:
    inline     inside the API (the default; fine for one small server)
    separate   only in the process above, so a slow mail never slows a page

Only one process does the work at a time: it holds the database lock
"finace_jobs" while it lives. The team page shows whether somebody has it.
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal

from starlette.concurrency import run_in_threadpool

from . import db

logger = logging.getLogger(__name__)
LOCK = "finace_jobs"


def mode() -> str:
    return "separate" if os.getenv("FIN_AI_JOBS", "inline").strip().lower() == "separate" else "inline"


def tidy_up() -> None:
    from . import security, sessions, statement_jobs
    for job in (statement_jobs.clean_up, sessions.purge_expired, security.purge_old_events,
                lambda: db.execute("DELETE FROM passkey_challenges WHERE expires_at < UTC_TIMESTAMP() - INTERVAL 1 HOUR"),
                lambda: db.execute("DELETE FROM parse_stats WHERE day < CURDATE() - INTERVAL 400 DAY")):
        try:
            job()
        except Exception:
            logger.warning("Tidying up skipped a step.", exc_info=True)


async def _tidy_loop(stop: asyncio.Event) -> None:
    while not stop.is_set():
        await run_in_threadpool(tidy_up)
        try:
            await asyncio.wait_for(stop.wait(), timeout=3600)
        except asyncio.TimeoutError:
            pass


def start(stop: asyncio.Event) -> list[asyncio.Task]:
    """The loops as tasks of the running event loop."""
    from . import extras, push
    tasks = [asyncio.create_task(push.push_loop(stop)), asyncio.create_task(_tidy_loop(stop))]
    if os.getenv("FIN_AI_WEEKLY_EMAILS", "true").lower() not in {"0", "false", "no", "off"}:
        tasks.append(asyncio.create_task(extras.weekly_loop(stop)))
    return tasks


def running() -> bool:
    """Is a separate jobs process alive?"""
    rows = db.execute(f"SELECT IS_USED_LOCK('{LOCK}') AS holder", fetch=True)
    return bool(rows and rows[0]["holder"])


def _hold(conn) -> bool:
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(f"SELECT GET_LOCK('{LOCK}', 0) AS got")
        return bool((cur.fetchone() or {}).get("got"))
    finally:
        cur.close()


async def main() -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for name in ("SIGINT", "SIGTERM"):
        try:
            loop.add_signal_handler(getattr(signal, name), stop.set)
        except (NotImplementedError, AttributeError):  # Windows: Ctrl+C ends the program
            pass
    tasks: list[asyncio.Task] = []
    conn = None
    try:
        while not stop.is_set():
            try:
                if conn is None:
                    conn = await run_in_threadpool(db.acquire)
                # Asking again each minute also keeps the connection awake and the lock ours.
                if await run_in_threadpool(_hold, conn):
                    if not tasks:
                        logger.info("Weekly e-mails and alerts run here.")
                        tasks = start(stop)
                elif not tasks:
                    logger.info("Another process already does this work. Waiting.")
            except Exception:
                logger.warning("No database connection; trying again in a minute.", exc_info=True)
                for task in tasks:  # without the lock another process may take over
                    task.cancel()
                if conn is not None:
                    db.release(conn)
                tasks, conn = [], None
            try:
                await asyncio.wait_for(stop.wait(), timeout=60)
            except asyncio.TimeoutError:
                pass
    finally:
        stop.set()
        for task in tasks:
            task.cancel()
        if conn is not None:
            db.release(conn)


if __name__ == "__main__":
    from .observability import configure_logging  # backend/.env is loaded by config, which db imports
    configure_logging()
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Stopped.")
