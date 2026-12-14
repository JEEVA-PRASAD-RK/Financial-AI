"""Fresh data without uploading statements.

* Bank SMS / alert e-mails: paste them (or forward the alert e-mails) and
  each debit or credit becomes a transaction.
* Receipts: a photo is read by the AI vision model (or Tesseract when it is
  installed) into a draft cash expense the user confirms.
* Manual entries: quick "I paid ₹200 cash for chai" rows.
* Forward-to-import: every user gets a private address
  <name>-<token>@<FIN_AI_IMPORT_DOMAIN>. The mail provider's inbound webhook
  (SendGrid Inbound Parse or Mailgun Routes) posts each e-mail to
  POST /inbound/email; PDF/CSV statements are parsed and saved, and alert
  e-mails in the body become transactions.
* Demo data: a realistic sample statement so a new user sees insights in a
  minute, removable with one click.

Manual, SMS, receipt and e-mail-alert rows live in manual_transactions and
are merged into every insight with statement transactions.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import logging
import os
import re
import secrets
from datetime import date, datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import db, insights, llm
from .auth import get_current_user
from . import reader
from .bank_parser import PdfLocked, categorise
from .checks import Day, Words
from .limits import WindowLimiter

logger = logging.getLogger(__name__)
router = APIRouter()

SMS_LIMIT = WindowLimiter("sms_import", 30, 3600, "Too many imports at once. Try again in a little while.")
RECEIPT_LIMIT = WindowLimiter("receipt_scan", 20, 3600, "Too many receipts at once. Try again in a little while.")
MAX_RECEIPT_BYTES = 6 * 1024 * 1024
MAX_EMAIL_BYTES = 12 * 1024 * 1024

# ── Bank SMS / alert parsing ────────────────────────────────────────────────
# The Finace phone app reads messages with the same rules (android/.../TransactionParser.java); change both together.
AMOUNT = r"(?:rs\.?|inr|₹)\s*([\d,]+(?:\.\d{1,2})?)"
BARE_AMOUNT = re.compile(r"\b(?:debited|credited|withdrawn)\s+(?:by|with|for|of)\s+([\d,]+(?:\.\d{1,2})?)(?![\d/-])", re.I)  # SBI leaves out "Rs"
DEBIT_WORDS = re.compile(r"\b(debited|spent|paid(?! you)|sent(?! you)|withdrawn|withdrawal|purchase|deducted|dr\b|transferred to|used for)", re.I)
CREDIT_WORDS = re.compile(r"\b(paid you|sent you|credited|received|deposited|refund(?:ed)?|cr\b|added to)", re.I)
SKIP = re.compile(r"\b(otp|one[\s-]?time password|will be debited|is due|due on|request(?:ed)? (?:money|payment)|declined|failed|"
                  r"unsuccessful|reversed? within|e-?mandate|minimum amount|statement (?:is|has been) generated"
                  # not yet, only maybe, or an offer
                  r"|(?:will|shall|may|can|to) be (?:auto[- ]?)?(?:credited|debited|deducted|refunded|deposited)"
                  r"|pre-?approved|eligible|apply now|use code|promo ?code|loan offer|personal loan of|instant loan"
                  r"|cashback (?:offer|on your next)|(?:get|win|earn) (?:up ?to |flat )?(?:rs\b|inr\b|₹))", re.I)
# The card company thanking you for paying its bill: the bank's own message already records it.
CARD_BILL = re.compile(r"\b(?:paid|payment|received|credited)\b[^.;]{0,60}\b(?:towards|for|to|on)\s+(?:your\s+)?(?:[a-z]+\s+){0,3}credit\s+card\b", re.I)
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
PAYEE_PATTERNS = [
    re.compile(r"\bto\s+vpa\s+([\w.\-]+@[\w.\-]+)", re.I),
    re.compile(r";\s*([A-Za-z][A-Za-z0-9 .&'\-]{1,40}?)\s+credited\b", re.I),  # ICICI: "debited ...; UBER INDIA credited"
    re.compile(r"(?:^|[:.!?]\s*)([A-Za-z][A-Za-z0-9 .&'\-]{1,40}?)\s+(?:has\s+)?(?:paid|sent) you\b", re.I),
    re.compile(r"\btowards\s+([A-Za-z0-9][A-Za-z0-9 &.*'_@\-]{1,40}?)(?=\s+(?:on|via|using|upi|ref|txn|avl|avbl|bal|\d)|[.,]|$)", re.I),
    re.compile(r"\bat\s+([A-Za-z0-9][A-Za-z0-9 &.*'_\-]{1,40}?)(?=\s+(?:on|via|using|txn|ref|avl|avbl|bal|\d)|[.,]|$)", re.I),
    re.compile(r"\bto\s+([A-Za-z0-9][A-Za-z0-9 &.*'_@\-]{1,40}?)(?=\s+(?:on|via|using|upi|ref|refno|txn|avl|avbl|bal|imps|neft|\d)|[.,]|$)", re.I),
    re.compile(r"\bfrom\s+(?:vpa\s+)?([A-Za-z0-9][A-Za-z0-9 &.*'_@\-]{1,40}?)(?=\s+(?:on|via|using|upi|ref|txn|avl|avbl|bal|imps|neft|\d)|[.,]|$)", re.I),
    re.compile(r"info[:\s]+([A-Za-z0-9/ .*@_\-]{3,50})", re.I),
]
REF = re.compile(r"\b(?:upi\s*ref(?:erence)?(?:\s*no)?|ref(?:erence)?\s*(?:no|number)?|txn\s*(?:id|no)?|rrn|utr(?:\s*no)?)"
                 r"[:.\s#]*((?=[A-Za-z0-9]*\d)[A-Za-z0-9]{6,22})", re.I)
NOT_PAYEE = re.compile(r"^(?:a/c\b|ac\b|acct\b|account\b|your\b|card\b|xx|x+\d|\d)", re.I)
UPI_PATH_REF = re.compile(r"\bUPI/(?:CR|DR)/(\d{9,})", re.I)

# Which bank and account a message is about. One phone can have accounts in
# several banks, so each row keeps the bank and the last 4 digits.
# (bank, words in the message text, letters in the SMS sender id such as VK-HDFCBK)
BANKS = [
    ("Indian Overseas Bank", r"indian\s+overseas(?:\s+bank)?|iob", r"IOB"),
    ("Indian Bank", r"indian\s+bank", r"INDBNK|INDIANBK"),
    ("SBI", r"sbi|state\s+bank(?:\s+of\s+india)?", r"SBI"),
    ("HDFC Bank", r"hdfc(?:\s+bank)?", r"HDFC"),
    ("ICICI Bank", r"icici(?:\s+bank)?", r"ICICI"),
    ("Axis Bank", r"axis\s+bank", r"AXIS"),
    ("Kotak Mahindra Bank", r"kotak(?:\s+mahindra)?(?:\s+bank)?", r"KOTAK|KKBK"),
    ("IDFC First Bank", r"idfc(?:\s+first)?(?:\s+bank)?", r"IDFC"),
    ("Canara Bank", r"canara(?:\s+bank)?", r"CANBNK|CANARA"),
    ("Bank of Baroda", r"bank\s+of\s+baroda", r"BOBSMS|BOBTXN|BARODA"),
    ("Punjab National Bank", r"punjab\s+national(?:\s+bank)?|pnb", r"PNB"),
    ("Union Bank", r"union\s+bank(?:\s+of\s+india)?", r"UNIONB|UBOI"),
    ("Yes Bank", r"yes\s+bank", r"YESBNK|YESBK"),
    ("Federal Bank", r"federal\s+bank", r"FEDBNK|FEDBK"),
    ("IndusInd Bank", r"indusind(?:\s+bank)?", r"INDUS"),
    ("AU Small Finance Bank", r"au\s+small\s+finance(?:\s+bank)?|au\s+bank", r"AUBANK|AUBNK"),
    ("Paytm Payments Bank", r"paytm\s+payments\s+bank", r"PAYTMB|PYTMBK"),
    ("Bandhan Bank", r"bandhan(?:\s+bank)?", r"BANDHN|BANDHAN"),
    ("slice", r"slice", r"SLICE"),
]
_BANK_TEXT = [(name, re.compile(rf"(?<![a-z@.])(?:{words})(?![a-z])", re.I)) for name, words, _ in BANKS]
_BANK_SENDER = [(name, re.compile(codes)) for name, _, codes in BANKS]
# "... call 1800 425 1400 -Indian Bank" / "... - slice"
TRAILER = re.compile(r"(?<![A-Za-z])[-–—]\s*([A-Za-z][A-Za-z&.]*(?:\s+[A-Za-z&.]+){0,3})\s*\.?\s*$")
ACCOUNT = re.compile(r"\b(?:a/c|acct?|account|card)\s*(?:no\.?|number)?\s*(?:ending(?:\s*with)?|[:\-])?\s*"
                     r"(?:x+|\*+)?\s*(\d{3,16})\b", re.I)
# Used on text whose runs of spaces are already single ones (parse_sms), so " ?" is
# enough; two "\s*" next to each other take very long on a message full of spaces.
BALANCE = re.compile(r"\b(?:avl\.?|avbl\.?|avail(?:able)?|clear|closing)? ?bal(?:ance)?\b\.?(?: in [^.;]{0,30}?)? ?(?:is|:|-)? ?"
                     r"(?:rs\.?|inr|₹) ?([\d,]+(?:\.\d{1,2})?)", re.I)
LIMIT = re.compile(r"\b(?:avl\.?|avbl\.?|available|total|credit)? ?(?:limit|lmt)\b\.? ?(?:is|:|-)? ?(?:rs\.?|inr|₹) ?[\d,]+(?:\.\d{1,2})?", re.I)


def bank_of(text: str, sender: str | None = None) -> str | None:
    """The bank a message is from: its sign-off, then its sender id, then the first bank named in it."""
    trailer = TRAILER.search(text or "")
    if trailer:
        for name, pattern in _BANK_TEXT:
            if pattern.match(trailer.group(1).strip()):
                return name
    code = re.sub(r"[^A-Z]", "", (sender or "").upper())
    if code:
        for name, pattern in _BANK_SENDER:
            if pattern.search(code):
                return name
    found = [(m.start(), name) for name, pattern in _BANK_TEXT for m in [pattern.search(text or "")] if m]
    return min(found)[1] if found else None


def account_of(text: str) -> str | None:
    """Masked account or card number, like XX1234."""
    match = ACCOUNT.search(text or "")
    return f"XX{match.group(1)[-4:]}" if match else None


def balance_of(text: str) -> float | None:
    match = BALANCE.search(text or "")
    if not match:
        return None
    try:
        value = float(match.group(1).replace(",", ""))
    except ValueError:
        return None
    return value if 0 <= value < 1e11 else None


def _parse_date(text: str, today: date) -> date:
    patterns = [
        (r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", lambda m: date(int(m[1]), int(m[2]), int(m[3]))),
        (r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})\b", lambda m: date(_year(m[3]), int(m[2]), int(m[1]))),
        (r"\b(\d{1,2})[-\s]?([A-Za-z]{3})[A-Za-z]*[-\s,']*(\d{2,4})?\b",
         lambda m: date(_year(m[3]) if m[3] else today.year, MONTHS[m[2].lower()], int(m[1]))),
    ]
    for pattern, build in patterns:
        for match in re.finditer(pattern, text):
            try:
                d = build(match)  # a Match supports m[1], m[2]...; bad months raise KeyError
            except (ValueError, KeyError, TypeError):
                continue
            if d > today + timedelta(days=1):
                d = d.replace(year=d.year - 1) if d.month > today.month else d
            if abs((today - d).days) <= 400:
                return d
    return today


def _year(raw) -> int:
    y = int(raw)
    return y + 2000 if y < 100 else y


def _payee(text: str) -> str:
    for pattern in PAYEE_PATTERNS:
        for match in pattern.finditer(text):
            name = re.sub(r"\s+", " ", match.group(1)).strip(" .-*")
            if len(name) >= 2 and not NOT_PAYEE.match(name):
                return name[:60]
    return ""


def parse_sms(message: str, today: date | None = None, sender: str | None = None) -> dict | None:
    """One bank SMS or alert e-mail → {date, description, amount, category, ref, bank, account, balance} or None."""
    today = today or date.today()
    text = re.sub(r"\s+", " ", message or "").strip()
    if len(text) < 15 or SKIP.search(text) or CARD_BILL.search(text):
        return None
    # "Avl Bal Rs 12,000" is the balance, never the payment, wherever it sits.
    money = LIMIT.sub(" ; ", BALANCE.sub(" ; ", text))
    amounts = list(re.finditer(AMOUNT, money, re.I)) or list(BARE_AMOUNT.finditer(money))
    if not amounts:
        return None
    debit = DEBIT_WORDS.search(text)
    credit = CREDIT_WORDS.search(text)
    if not debit and not credit:
        return None
    # Whichever word comes first decides ("debited ... credited to beneficiary" is a debit).
    is_credit = bool(credit and (not debit or credit.start() < debit.start()))
    # The transaction amount is the first one; a later "Avl Bal Rs ..." is the balance.
    amount = float(amounts[0].group(1).replace(",", ""))
    if amount <= 0 or amount > 1e8:
        return None
    payee = ("ATM withdrawal" if not is_credit and re.search(r"\bwithdrawn\b|\bATM\b", text, re.I) else _payee(text)) \
        or ("Bank credit" if is_credit else "Bank debit")
    ref_match = REF.search(text) or UPI_PATH_REF.search(text)
    ref = ref_match.group(1) if ref_match else ""
    description = payee if not ref else f"{payee} (ref {ref[-6:]})"
    return {
        "date": _parse_date(text, today),
        "description": description[:200],
        "amount": round(amount if is_credit else -amount, 2),
        "category": categorise(payee + " " + text),
        "ref": ref,
        "bank": bank_of(text, sender),
        "account": account_of(text),
        "balance": balance_of(text),
    }


CHAT_HEADER = re.compile(r"\[\d{1,2}:\d{2}\s*[ap]m,\s*\d{1,2}/\d{1,2}/\d{2,4}\]\s*[^:\[\]\n]{1,40}:\s*", re.I)
# "...-Indian Bank, Rs.200 debited..." (two messages pasted with no line break)
GLUED = re.compile(r"([-–]\s*[A-Za-z][A-Za-z &.]{1,24}),\s*(?=(?:Rs\.?|INR|₹|Your\b|Sent\b|Dear\b))")


def split_messages(text: str) -> list[str]:
    text = (text or "").replace("\r\n", "\n").strip()
    if not text:
        return []
    # A WhatsApp export ("[5:56 pm, 05/11/2026] Name: ...") and messages
    # glued after a bank's sign-off become one message per block.
    text = CHAT_HEADER.sub("\n\n", text)
    text = GLUED.sub(lambda m: m.group(1) + "\n\n", text).strip()
    blocks = [b for b in re.split(r"\n\s*\n", text) if b.strip()]
    if len(blocks) == 1:
        lines = [l for l in text.split("\n") if l.strip()]
        # One message per line when every line carries an amount (copied lists).
        if len(lines) > 1 and all(re.search(AMOUNT, l, re.I) for l in lines):
            return lines
    return blocks


def payment_key(basis: str) -> str:
    """Finds a payment that is already saved (the column holds 40 letters).

    Changing this needs a migration for the rows people already have; see
    PAYMENT_KEYS_2027_09 in migrations.py."""
    return hashlib.sha256(basis.encode()).hexdigest()[:40]


def _fingerprint(user_id: int, d: date, amount: float, description: str, ref: str = "") -> str:
    basis = f"{user_id}|{ref}" if ref else f"{user_id}|{d.isoformat()}|{amount:.2f}|{description.lower()[:60]}"
    return payment_key(basis)


def save_manual(user_id: int, rows: list[dict], source: str) -> dict:
    added = skipped = 0
    for r in rows:
        fp = r.get("fingerprint") or _fingerprint(user_id, r["date"], r["amount"], r["description"], r.get("ref") or r.get("nonce", ""))
        exists = db.execute("SELECT id FROM manual_transactions WHERE user_id=%s AND fingerprint=%s", (user_id, fp), fetch=True)
        if exists:
            skipped += 1
            continue
        db.execute(
            "INSERT INTO manual_transactions (user_id, txn_date, description, amount, category, source, fingerprint, "
            "bank, account_mask, balance, ref, txn_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (user_id, r["date"], r["description"][:200], r["amount"], (r.get("category") or "Others")[:60], source, fp,
             (r.get("bank") or None) and r["bank"][:60], r.get("account") or None, r.get("balance"),
             (r.get("ref") or None) and r["ref"][:80], r.get("at")))
        added += 1
    return {"added": added, "skipped": skipped}


def log_import(user_id: int, source: str, status: str, detail: str = "") -> None:
    try:
        db.execute("INSERT INTO import_log (user_id, source, status, detail) VALUES (%s,%s,%s,%s)",
                   (user_id, source, status, detail[:255]))
    except Exception:
        logger.debug("import_log write skipped", exc_info=True)


class SmsIn(BaseModel):
    text: str = Field(min_length=10, max_length=60_000)
    preview: bool = False


@router.post("/import/sms")
def import_sms(body: SmsIn, current_user: dict = Depends(get_current_user)):
    SMS_LIMIT.hit(f"user:{current_user['id']}")
    parsed = [p for p in (parse_sms(m) for m in split_messages(body.text)) if p]
    rows = [{**p, "date": p["date"]} for p in parsed]
    if body.preview:
        return {"transactions": [{**r, "date": r["date"].isoformat()} for r in rows], "count": len(rows)}
    if not rows:
        raise HTTPException(422, detail="No debits or credits found. Paste the bank's SMS or alert text as it is.")
    result = save_manual(current_user["id"], rows, "sms")
    log_import(current_user["id"], "sms", "ok", f"{result['added']} added, {result['skipped']} already there")
    from .admin import record_event
    record_event(current_user["id"], "import_sms", str(result["added"]))
    return result


# ── Manual entries and receipts ─────────────────────────────────────────────
class ManualIn(BaseModel):
    date: Day
    description: Words = Field(min_length=1, max_length=200)
    amount: float = Field(gt=0, le=1e8)
    kind: str = Field(default="debit", pattern="^(debit|credit)$")
    category: str = Field(default="", max_length=60)
    source: str = Field(default="manual", pattern="^(manual|receipt)$")
    # Made up by the page for an entry typed offline, so sending it twice saves it once.
    client_id: str = Field(default="", pattern=r"^[A-Za-z0-9-]{0,40}$")


@router.post("/transactions/manual")
def add_manual(body: ManualIn, background: BackgroundTasks, current_user: dict = Depends(get_current_user)):
    if body.date > date.today() + timedelta(days=1):
        raise HTTPException(400, detail="That date is in the future.")
    amount = body.amount if body.kind == "credit" else -body.amount
    row = {"date": body.date, "description": body.description.strip(), "amount": round(amount, 2),
           "category": body.category.strip() or categorise(body.description)}
    # Manual rows can repeat (two chais on the same day), so make each unique.
    row["nonce"] = f"page:{body.client_id}" if body.client_id else secrets.token_hex(6)
    uid = current_user["id"]
    if save_manual(uid, [row], body.source)["added"] and amount < 0:
        from . import push  # local import: push is loaded after this module
        background.add_task(push.after_new_payment, uid)
    return {"saved": True, "category": row["category"], "left": _left_after(uid, row)}


def _left_after(user_id: int, row: dict) -> dict | None:
    """What this payment leaves in its budget this month, for the page's "saved" message."""
    if row["amount"] >= 0:
        return None
    try:
        month = insights.month_key(row["date"])
        for b in insights.budget_status(user_id):
            if b["category"] == row["category"] and b["month"] == month:
                return {"category": b["category"], "left": round(b["limit"] - b["spent"]), "pct": b["pct"]}
    except Exception:
        logger.debug("No budget line for the saved message.", exc_info=True)
    return None


@router.delete("/transactions/manual/{txn_id}")
def delete_manual(txn_id: int, current_user: dict = Depends(get_current_user)):
    if not db.execute("SELECT id FROM manual_transactions WHERE id=%s AND user_id=%s", (txn_id, current_user["id"]), fetch=True):
        raise HTTPException(404, detail="That transaction isn't there any more.")
    db.execute("DELETE FROM manual_transactions WHERE id=%s AND user_id=%s", (txn_id, current_user["id"]))
    return {"deleted": True}


@router.get("/transactions/all")
def all_transactions(current_user: dict = Depends(get_current_user)):
    txns = insights.all_transactions(current_user["id"])
    return {"transactions": [{
        "date": t["date"].isoformat(), "desc": t["desc"], "amount": t["amount"], "cat": t["cat"],
        "source": t.get("source", "statement"), "id": t.get("manual_id"),
    } for t in reversed(txns)]}


@router.get("/import/accounts")
def bank_accounts(current_user: dict = Depends(get_current_user)):
    """Each bank account seen in SMS or the phone app: money in, money out and the last balance."""
    rows = db.execute(
        "SELECT bank, account_mask, COUNT(*) AS n, "
        "SUM(CASE WHEN amount > 0 THEN amount ELSE 0 END) AS money_in, "
        "SUM(CASE WHEN amount < 0 THEN -amount ELSE 0 END) AS money_out, MAX(txn_date) AS last_date "
        "FROM manual_transactions WHERE user_id=%s AND bank IS NOT NULL "
        "GROUP BY bank, account_mask ORDER BY n DESC LIMIT 20", (current_user["id"],), fetch=True) or []
    out = []
    for r in rows:
        last = db.execute(
            "SELECT balance, txn_date FROM manual_transactions WHERE user_id=%s AND bank=%s AND account_mask<=>%s "
            "AND balance IS NOT NULL ORDER BY txn_date DESC, COALESCE(txn_at, created_at) DESC, id DESC LIMIT 1",
            (current_user["id"], r["bank"], r["account_mask"]), fetch=True)
        out.append({"bank": r["bank"], "account": r["account_mask"], "transactions": int(r["n"]),
                    "money_in": round(float(r["money_in"] or 0), 2), "money_out": round(float(r["money_out"] or 0), 2),
                    "last_date": r["last_date"].isoformat() if r.get("last_date") else None,
                    "balance": float(last[0]["balance"]) if last else None,
                    "balance_date": last[0]["txn_date"].isoformat() if last else None})
    return {"accounts": out}


RECEIPT_PROMPT = (
    "Read this shop receipt or bill. Reply with JSON only, no prose: "
    '{"merchant": string, "total": number, "date": "YYYY-MM-DD" or null, "category": one of '
    '["Food & Dining","Shopping","Transport","Health","Entertainment","Rent & Utilities","Mobile & Internet","Education","Others"]}. '
    "total is the final amount paid in rupees."
)


def _receipt_from_text(text: str) -> dict:
    totals = re.findall(r"(?:grand\s*total|net\s*(?:amount|payable)|total(?:\s*amount)?|amount\s*paid)[^\d]{0,15}([\d,]+(?:\.\d{1,2})?)", text, re.I)
    amount = float(totals[-1].replace(",", "")) if totals else None
    lines = [l.strip() for l in text.splitlines() if len(l.strip()) > 2]
    merchant = next((l for l in lines[:5] if re.search(r"[A-Za-z]{3}", l)), "Receipt")
    found = _parse_date(text, date.today())
    return {"merchant": merchant[:60], "total": amount, "date": found.isoformat(), "category": categorise(merchant)}


@router.post("/receipts/scan")
async def scan_receipt(file: UploadFile = File(...), current_user: dict = Depends(get_current_user)):
    from . import images
    return await read_receipt(await file.read(images.MAX_IMAGE_BYTES + 1), current_user["id"])


async def read_receipt(data: bytes, user_id: int) -> dict:
    """{merchant, amount, date, category} from a receipt photo (website and phone app)."""
    RECEIPT_LIMIT.hit(f"user:{user_id}")
    from . import images
    if len(data) > images.MAX_IMAGE_BYTES:
        raise HTTPException(413, detail="Photos can be up to 10 MB.")
    try:
        # Any phone photo (HEIC included) → upright, smaller JPEG without location data.
        data_url = await run_in_threadpool(images.to_data_url, data)
    except images.ImageError as exc:
        raise HTTPException(400, detail=str(exc)) from None
    data = base64.b64decode(data_url.split(",", 1)[1])
    kind = "image/jpeg"
    draft = None
    usage: dict = {}
    if os.getenv("FIN_AI_OPENROUTER_API_KEY"):
        try:
            content = [{"type": "text", "text": RECEIPT_PROMPT},
                       {"type": "image_url", "image_url": {"url": f"data:{kind};base64,{base64.b64encode(data).decode()}"}}]
            reply = await llm.chat([{"role": "user", "content": content}],
                                   model=llm.MODEL_VISION, usage=usage, temperature=0)
            match = re.search(r"\{.*\}", reply, re.S)
            draft = json.loads(match.group(0)) if match else None
        except Exception:
            logger.info("Vision receipt read failed; trying OCR.")
        try:
            from .main import _record_usage
            await run_in_threadpool(_record_usage, user_id, usage)
        except Exception:
            pass
    if not draft:
        try:
            import pytesseract
            from PIL import Image
            text = await run_in_threadpool(pytesseract.image_to_string, Image.open(io.BytesIO(data)))
            draft = _receipt_from_text(text)
        except Exception:
            raise HTTPException(422, detail="Couldn't read that receipt. Try a sharper, well-lit photo, or type it in.") from None
    try:
        total = round(float(draft.get("total") or 0), 2)
    except (TypeError, ValueError):
        total = 0
    when = draft.get("date") or date.today().isoformat()
    try:
        when = date.fromisoformat(str(when)[:10])
        if when > date.today() or (date.today() - when).days > 400:
            when = date.today()
    except ValueError:
        when = date.today()
    from .admin import record_event
    record_event(user_id, "receipt_scan")
    return {"merchant": str(draft.get("merchant") or "Receipt")[:60], "amount": total, "date": when.isoformat(),
            "category": str(draft.get("category") or "Others")[:60]}


# ── Forward-to-import (inbound e-mail) ──────────────────────────────────────
TOKEN_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"


def import_domain() -> str:
    return os.getenv("FIN_AI_IMPORT_DOMAIN", "").strip().lower()


def ensure_import_token(user_id: int) -> str:
    rows = db.execute("SELECT import_token FROM users WHERE id=%s", (user_id,), fetch=True)
    if rows and rows[0]["import_token"]:
        return rows[0]["import_token"]
    token = "".join(secrets.choice(TOKEN_ALPHABET) for _ in range(10))
    db.execute("UPDATE users SET import_token=%s WHERE id=%s AND import_token IS NULL", (token, user_id))
    return ensure_import_token(user_id)


def import_address(user: dict) -> str | None:
    domain = import_domain()
    if not domain:
        return None
    slug = re.sub(r"[^a-z0-9]+", "", (user.get("full_name") or "me").split(" ")[0].lower())[:12] or "me"
    return f"{slug}-{ensure_import_token(user['id'])}@{domain}"


@router.get("/import/address")
def get_import_address(current_user: dict = Depends(get_current_user)):
    rows = db.execute("SELECT source, status, detail, created_at FROM import_log WHERE user_id=%s ORDER BY id DESC LIMIT 8",
                      (current_user["id"],), fetch=True) or []
    return {"address": import_address(current_user), "configured": bool(import_domain()),
            "log": [{**r, "created_at": r["created_at"].isoformat() if r.get("created_at") else None} for r in rows]}


@router.post("/import/address/regenerate")
def regenerate_import_address(current_user: dict = Depends(get_current_user)):
    db.execute("UPDATE users SET import_token=NULL WHERE id=%s", (current_user["id"],))
    return get_import_address(current_user)


def save_statement(user_id: int, parsed: dict, label: str, source: str) -> int:
    from .features import apply_rules
    txns = apply_rules(user_id, parsed["transactions"])
    totals: dict[str, float] = {}
    for t in txns:
        if t.get("amount", 0) < 0:
            totals[t.get("cat") or "Others"] = round(totals.get(t.get("cat") or "Others", 0) + abs(t["amount"]), 2)
    with db.transaction() as cur:
        return insights.store_statement(
            cur, user_id, label=label[:100], total_income=parsed.get("total_income", 0),
            total_expense=parsed.get("total_expense", 0), transactions=txns,
            cat_totals_json=json.dumps(totals), source=source)["id"]


def _inbound_secret_ok(request: Request) -> bool:
    """The secret arrives in a header or as the Basic-auth password, never in the
    address itself: addresses end up in web-server logs."""
    expected = os.getenv("FIN_AI_INBOUND_SECRET", "")
    given = request.headers.get("x-finace-inbound-secret") or ""
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    if not given and scheme.lower() == "basic":
        try:
            given = base64.b64decode(value).decode("utf-8").partition(":")[2]
        except ValueError:
            given = ""
    return bool(expected) and hmac.compare_digest(given.encode(), expected.encode())


@router.post("/inbound/email", include_in_schema=False)
async def inbound_email(request: Request):
    """Webhook for SendGrid Inbound Parse / Mailgun Routes (multipart form)."""
    if not _inbound_secret_ok(request):
        raise HTTPException(403, detail="Forbidden")
    if int(request.headers.get("content-length") or 0) > MAX_EMAIL_BYTES:
        raise HTTPException(413, detail="Too large")
    form = await request.form()
    recipients = " ".join(str(form.get(k) or "") for k in ("to", "recipient", "envelope"))
    domain = re.escape(import_domain() or "")
    match = re.search(r"[a-z0-9]+-([a-z0-9]{10})@" + domain, recipients.lower()) if domain else None
    if not match:
        return {"ok": True, "ignored": "no matching address"}  # 200 so the provider doesn't retry
    rows = db.execute("SELECT id, full_name FROM users WHERE import_token=%s AND is_verified=1", (match.group(1),), fetch=True)
    if not rows:
        return {"ok": True, "ignored": "unknown address"}
    user_id = rows[0]["id"]
    subject = str(form.get("subject") or "")[:80]
    results = []
    for key, value in form.multi_items():
        if not hasattr(value, "read"):
            continue
        name = (getattr(value, "filename", "") or key).lower()
        data = await value.read()
        if name.endswith((".pdf", ".xlsx", ".xls", ".csv", ".txt")):
            try:
                parsed = await run_in_threadpool(reader.read, data, name)
                if parsed["transactions"]:
                    await run_in_threadpool(save_statement, user_id, parsed, f"E-mail: {subject or name}", "email")
                    results.append(f"{name}: {len(parsed['transactions'])} transactions")
                    check = (parsed.get("trust") or {}).get("status") == "check"
                    log_import(user_id, "email", "ok", f"{name}: {len(parsed['transactions'])} transactions"
                               + (" (some don't fit the bank's balance, please check)" if check else ""))
                else:
                    log_import(user_id, "email", "empty", f"{name}: no transactions found")
            except Exception as exc:
                if not isinstance(exc, (PdfLocked, reader.CantRead)):
                    logger.warning("A mailed statement could not be read.", exc_info=True)
                log_import(user_id, "email", "error",
                           f"{name}: password-protected PDF, upload it on the Dashboard and type its password"
                           if isinstance(exc, PdfLocked) else f"{name}: could not read this statement")
    body = str(form.get("text") or form.get("body-plain") or form.get("stripped-text") or "")
    if body:
        alerts = [p for p in (parse_sms(m) for m in split_messages(body[:20000])) if p]
        if alerts:
            saved = await run_in_threadpool(save_manual, user_id, alerts, "email")
            log_import(user_id, "email", "ok", f"alert e-mail: {saved['added']} transaction(s)")
            results.append("alerts")
    if not results:
        log_import(user_id, "email", "empty", f"Nothing to import in \"{subject}\"")
    return {"ok": True, "imported": results}


# ── Demo data (guided first run) ────────────────────────────────────────────
def demo_transactions(today: date | None = None) -> list[dict]:
    """Three months of believable spending: fixed bills on fixed days, everyday
    spending on varied days and amounts (so it isn't mistaken for bills)."""
    import random

    today = today or date.today()
    out = []

    def add(day: date, desc: str, amount: float, cat: str):
        if day <= today:
            out.append({"date": day.strftime("%d/%m/%Y"), "desc": desc, "amount": round(amount, 2),
                        "type": "Credit" if amount > 0 else "Debit", "cat": cat})

    first_this = today.replace(day=1)
    months = []
    m = first_this
    for _ in range(3):
        months.insert(0, m)
        m = (m - timedelta(days=1)).replace(day=1)
    for first in months:
        rng = random.Random(first.toordinal())  # same sample every time for the same month
        last = (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)

        def on(d):
            return first.replace(day=min(d, last.day))
        # Fixed income and bills
        add(on(1), "SALARY CREDIT DEMO TECH PVT LTD", 72000, "Salary / Income")
        add(on(2), "UPI/NETFLIX.COM", -649, "Entertainment")
        add(on(3), "AIRTEL POSTPAID BILL", -499, "Mobile & Internet")
        add(on(5), "RENT TRANSFER HOUSE OWNER", -18000, "Rent & Utilities")
        add(on(10), "SIP AXIS ELSS TAX SAVER", -3000, "Investment")
        add(on(12), "TNEB ELECTRICITY BILL", -rng.randrange(900, 2100, 10), "Rent & Utilities")
        # Everyday spending: varied days and amounts
        for desc, cat, times, low, high in (
            ("UPI/SWIGGY", "Food & Dining", (5, 9), 160, 720), ("UPI/ZOMATO", "Food & Dining", (2, 5), 180, 650),
            ("UPI/BIGBASKET", "Shopping", (2, 4), 600, 2600), ("UPI/UBER INDIA", "Transport", (4, 9), 90, 480),
            ("UPI/CHAI POINT", "Food & Dining", (4, 10), 40, 160), ("AMAZON PAY", "Shopping", (1, 3), 350, 3800),
            ("INDIAN OIL PETROL", "Transport", (1, 3), 500, 1600), ("APOLLO PHARMACY", "Health", (0, 2), 120, 900),
            ("PVR CINEMAS", "Entertainment", (0, 2), 300, 900),
        ):
            for _ in range(rng.randint(*times)):
                add(on(rng.randint(1, last.day)), desc, -rng.randrange(low, high, 10), cat)
    return sorted(out, key=lambda t: datetime.strptime(t["date"], "%d/%m/%Y"))


@router.get("/demo")
def demo_status(current_user: dict = Depends(get_current_user)):
    rows = db.execute("SELECT COUNT(*) AS n FROM user_statements WHERE user_id=%s AND source='demo'", (current_user["id"],), fetch=True)
    real = db.execute("SELECT COUNT(*) AS n FROM user_statements WHERE user_id=%s AND source<>'demo'", (current_user["id"],), fetch=True)
    manual = db.execute("SELECT COUNT(*) AS n FROM manual_transactions WHERE user_id=%s", (current_user["id"],), fetch=True)
    return {"demo": bool(rows and rows[0]["n"]), "has_real_data": bool((real and real[0]["n"]) or (manual and manual[0]["n"]))}


@router.post("/demo/load")
def demo_load(current_user: dict = Depends(get_current_user)):
    if demo_status(current_user)["demo"]:
        return {"loaded": True}
    txns = demo_transactions()
    income = sum(t["amount"] for t in txns if t["amount"] > 0)
    expense = -sum(t["amount"] for t in txns if t["amount"] < 0)
    save_statement(current_user["id"], {"transactions": txns, "total_income": income, "total_expense": expense},
                   "Demo data", "demo")
    from .admin import record_event
    record_event(current_user["id"], "demo_loaded")
    return {"loaded": True}


@router.post("/demo/clear")
def demo_clear(current_user: dict = Depends(get_current_user)):
    db.execute("DELETE FROM user_statements WHERE user_id=%s AND source='demo'", (current_user["id"],))
    return {"loaded": False}
