"""Reading a statement in the background, with progress.

POST /statement/read        a file → the rows straight away when it's quick,
                            otherwise {id, state: "reading"}
GET  /statement/read/{id}   {state: reading | done | failed, page, pages, result}

A long PDF takes many seconds of work. At most two are read at once on each
server process, the others wait, and the website stays quick for everybody.
The file itself is never stored; the rows found are kept encrypted until the
page has fetched them (a few minutes, one hour at the most).

Also here: the columns a person corrected (remembered per layout) and counts
of how reading went per bank, without any person, file or amount.
"""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time
from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, Depends, File, Form, HTTPException, Path, UploadFile
from starlette.concurrency import run_in_threadpool

from . import crypto, db, reader
from .auth import get_current_user
from .bank_parser import IFSC_BANKS, PdfLocked, pdf_locked_error, unlock_pdf
from .limits import WindowLimiter

logger = logging.getLogger(__name__)
router = APIRouter()

READ_LIMIT = WindowLimiter("statement_read", 40, 3600, "That's a lot of statements at once. Try again in a little while.")
POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="statement")
QUICK_SECONDS = 2.5
STALE_MINUTES = 6
MAX_WAITING = 3  # per person
NOTHING = "No payments found in this file. Is it a bank statement with dates and amounts?"
KNOWN_BANKS = set(IFSC_BANKS.values()) | {"Paytm UPI"}


# ── Counts, for the team page ───────────────────────────────────────────────
def count(bank: str, kind: str, outcome: str) -> None:
    """One more statement read. Only names Finace knows are kept, never a heading from a file."""
    try:
        db.execute("INSERT INTO parse_stats (day, bank, kind, outcome, n) VALUES (CURDATE(),%s,%s,%s,1) ON DUPLICATE KEY UPDATE n=n+1",
                   (bank if bank in KNOWN_BANKS else "Unknown", kind[:8], outcome))
    except Exception:
        logger.debug("Reading count not saved.", exc_info=True)


def reading_stats(days: int = 30) -> list[dict]:
    """How often each bank's statements were read well, worst first."""
    rows = db.execute("SELECT bank, kind, outcome, SUM(n) AS n FROM parse_stats WHERE day > CURDATE() - INTERVAL %s DAY GROUP BY bank, kind, outcome",
                      (days,), fetch=True) or []
    table: dict[tuple, dict] = {}
    for r in rows:
        line = table.setdefault((r["bank"], r["kind"]), {"bank": r["bank"], "kind": r["kind"], "total": 0, "matched": 0, "unknown": 0, "check": 0, "failed": 0})
        line["total"] += int(r["n"])
        line[r["outcome"] if r["outcome"] in ("matched", "unknown", "check") else "failed"] += int(r["n"])
    for line in table.values():
        line["problem_pct"] = round((line["check"] + line["failed"]) / line["total"] * 100) if line["total"] else 0
    return sorted(table.values(), key=lambda x: (-(x["check"] + x["failed"]), -x["total"]))[:40]


# ── Remembered columns ──────────────────────────────────────────────────────
def layouts_of(user_id: int) -> dict:
    rows = db.execute("SELECT signature, columns_json FROM statement_layouts WHERE user_id=%s", (user_id,), fetch=True) or []
    out = {}
    for r in rows:
        try:
            out[r["signature"]] = json.loads(r["columns_json"])
        except ValueError:
            continue
    return out


def remember_layout(user_id: int, signature: str, columns: dict) -> None:
    db.execute("INSERT INTO statement_layouts (user_id, signature, columns_json) VALUES (%s,%s,%s) "
               "ON DUPLICATE KEY UPDATE columns_json=VALUES(columns_json)", (user_id, signature, json.dumps(columns)))


# ── The work ────────────────────────────────────────────────────────────────
def read_for(user_id: int, data: bytes, filename: str, password: str = "", columns: dict | None = None, progress=lambda done, total: None) -> dict:
    """Read a statement for a person: their columns, their categories, and one more count."""
    from .features import apply_rules
    suffix = (filename.rsplit(".", 1)[-1] if "." in filename else "").lower()[:8]
    try:
        result = reader.read(data, filename, password=password, columns=columns, layouts=layouts_of(user_id), progress=progress)
    except PdfLocked:
        raise
    except reader.CantRead:
        count("Unknown", suffix, "refused")
        raise
    except Exception:
        count("Unknown", suffix, "error")
        raise
    rows = result["transactions"]
    count(result["bank"], result["kind"], result["trust"]["status"] if rows else "none")
    if rows:
        if columns and result.get("layout"):
            try:
                remember_layout(user_id, result["layout"]["signature"], result["layout"]["columns"])
            except Exception:
                logger.warning("Columns not remembered.", exc_info=True)
        try:
            result["transactions"] = apply_rules(user_id, rows)
        except Exception:
            logger.warning("Could not apply saved categories.", exc_info=True)
    return result


def _work(job_id: str, user_id: int, data: bytes, filename: str, password: str, columns: dict | None) -> None:
    last = [0.0]

    def progress(done: int, total: int) -> None:
        if time.monotonic() - last[0] > 0.6 or done == total:
            last[0] = time.monotonic()
            try:
                db.execute("UPDATE statement_jobs SET state='reading', pages_done=%s, pages=%s, updated_at=NOW() WHERE id=%s", (done, total, job_id))
            except Exception:
                logger.debug("Progress not saved.", exc_info=True)
    try:
        result = read_for(user_id, data, filename, password, columns, progress)
        answer, state = ({"result": result}, "done")
    except reader.CantRead as exc:
        answer, state = {"detail": str(exc)}, "failed"
    except PdfLocked as exc:
        answer, state = {"detail": pdf_locked_error(exc).detail, "locked": str(exc)}, "failed"
    except Exception:
        logger.exception("Reading a statement failed.")
        answer, state = {"detail": "We couldn't read this statement. Try another file or paste the rows as text."}, "failed"
    try:
        db.execute("UPDATE statement_jobs SET state=%s, result=%s, updated_at=NOW() WHERE id=%s", (state, crypto.seal(json.dumps(answer, default=str)), job_id))
    except Exception:
        logger.exception("A statement was read but its rows could not be kept.")


def clean_up() -> None:
    db.execute("DELETE FROM statement_jobs WHERE created_at < NOW() - INTERVAL 1 HOUR OR (fetched=1 AND updated_at < NOW() - INTERVAL 5 MINUTE)")


def _status(job_id: str, user_id: int) -> dict:
    rows = db.execute("SELECT state, pages_done, pages, result, fetched, TIMESTAMPDIFF(MINUTE, updated_at, NOW()) AS quiet FROM statement_jobs "
                      "WHERE id=%s AND user_id=%s", (job_id, user_id), fetch=True)
    if not rows:
        raise HTTPException(404, detail="That statement isn't here any more. Please add the file again.")
    row = rows[0]
    if row["state"] in ("done", "failed"):
        if not row["fetched"]:
            db.execute("UPDATE statement_jobs SET fetched=1, updated_at=NOW() WHERE id=%s", (job_id,))
        answer = crypto.open_json(row["result"], {})
        result = answer.get("result")
        if result is not None and not result["transactions"]:
            answer["detail"] = NOTHING
        return {"id": job_id, "state": row["state"], "page": row["pages_done"], "pages": row["pages"], **answer}
    if (row["quiet"] or 0) >= STALE_MINUTES:
        db.execute("DELETE FROM statement_jobs WHERE id=%s", (job_id,))
        return {"id": job_id, "state": "failed", "detail": "Reading stopped. Please add the file again."}
    return {"id": job_id, "state": "reading", "page": row["pages_done"], "pages": row["pages"]}


def _new_job(user_id: int) -> str:
    clean_up()
    waiting = db.execute("SELECT COUNT(*) AS n FROM statement_jobs WHERE user_id=%s AND state IN ('waiting','reading') "
                         "AND updated_at > NOW() - INTERVAL %s MINUTE", (user_id, STALE_MINUTES), fetch=True)
    if waiting and int(waiting[0]["n"]) >= MAX_WAITING:
        raise HTTPException(429, detail="Your other statements are still being read. Wait for them first.")
    job_id = secrets.token_hex(16)
    db.execute("INSERT INTO statement_jobs (id, user_id, state, created_at, updated_at) VALUES (%s,%s,'waiting',NOW(),NOW())", (job_id, user_id))
    return job_id


@router.post("/statement/read")
async def start_reading(file: UploadFile = File(...), password: str = Form("", max_length=128), columns: str = Form("", max_length=600),
                        current_user: dict = Depends(get_current_user)):
    uid = current_user["id"]
    READ_LIMIT.hit(f"user:{uid}")
    data = await file.read(reader.MAX_BYTES + 1)
    if len(data) > reader.MAX_BYTES:
        raise HTTPException(413, detail="Statements can be up to 10 MB.")
    if not data.strip():
        raise HTTPException(400, detail="That file is empty.")
    chosen = None
    if columns:
        try:
            chosen = json.loads(columns)
        except ValueError:
            chosen = None
        if not isinstance(chosen, dict):
            raise HTTPException(400, detail="Choose the columns again.")
    if data.startswith(b"%PDF"):
        try:
            data = await run_in_threadpool(unlock_pdf, data, password)  # asks for the password before any waiting
        except PdfLocked as locked:
            raise pdf_locked_error(locked) from None
    job_id = await run_in_threadpool(_new_job, uid)
    work = asyncio.get_running_loop().run_in_executor(POOL, _work, job_id, uid, data, (file.filename or "")[:200], "", chosen)
    await asyncio.wait({work}, timeout=QUICK_SECONDS)
    return await run_in_threadpool(_status, job_id, uid)


@router.get("/statement/read/{job_id}")
def reading_status(job_id: str = Path(pattern=r"^[0-9a-f]{32}$"), current_user: dict = Depends(get_current_user)):
    return _status(job_id, current_user["id"])
