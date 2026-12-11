"""Server-side storage and account features.

Everything here is keyed to the signed-in user (no ``user_id`` parameters to
get wrong) and uses Pydantic request models for validation.

* Goals and reminders: previously only in the browser, so they vanished on a
  new device or when site data was cleared.
* Chat conversations: list, open, rename, delete, import.
* Statement history, monthly totals and budget status (charts and alerts).
* Category corrections that are remembered for future statements.
* Data export and account deletion.
"""

from __future__ import annotations

import json
import re
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from . import crypto, db, insights, sessions
from .auth import get_current_user

router = APIRouter(tags=["Account data"])

MAX_GOALS = 20
MAX_NOTIFICATIONS = 300
MAX_CONVERSATIONS = 200
MAX_MESSAGES_PER_CONVERSATION = 400


# ── Goals ───────────────────────────────────────────────────────────────────
class Goal(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    icon: str = Field(default="🎯", max_length=16)
    target: float = Field(default=0, ge=0, le=1e12)
    saved: float = Field(default=0, ge=0, le=1e12)
    color: str = Field(default="var(--teal)", max_length=40)
    target_date: date | None = None

    @field_validator("color")
    @classmethod
    def safe_color(cls, value: str) -> str:
        # Rendered into a style attribute: allow CSS variables and hex colours only.
        return value if re.fullmatch(r"var\(--[a-z0-9-]{1,30}\)|#[0-9a-fA-F]{3,8}", value) else "var(--teal)"


class GoalList(BaseModel):
    goals: list[Goal] = Field(default_factory=list, max_length=MAX_GOALS)


def _goal_rows(user_id: int) -> list[dict]:
    rows = db.execute(
        "SELECT name, icon, target, saved, color, target_date FROM user_goals WHERE user_id=%s ORDER BY sort_order, id",
        (user_id,), fetch=True,
    ) or []
    return [{"name": r["name"], "icon": r["icon"] or "🎯", "target": float(r["target"] or 0),
             "saved": float(r["saved"] or 0), "color": r["color"] or "var(--teal)",
             "target_date": r["target_date"].isoformat() if r.get("target_date") else None,
             "plan": insights.goal_plan(float(r["target"] or 0), float(r["saved"] or 0), r.get("target_date"))}
            for r in rows]


@router.get("/goals")
def get_goals(current_user: dict = Depends(get_current_user)):
    return {"goals": _goal_rows(current_user["id"])}


@router.put("/goals")
def replace_goals(body: GoalList, current_user: dict = Depends(get_current_user)):
    with db.transaction() as cur:
        cur.execute("DELETE FROM user_goals WHERE user_id=%s", (current_user["id"],))
        for index, goal in enumerate(body.goals):
            cur.execute(
                "INSERT INTO user_goals (user_id, name, icon, target, saved, color, sort_order, target_date) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                (current_user["id"], goal.name.strip(), goal.icon, round(goal.target, 2),
                 round(goal.saved, 2), goal.color, index, goal.target_date),
            )
    return {"goals": _goal_rows(current_user["id"])}


# ── Reminders / notifications ──────────────────────────────────────────────
class NotificationList(BaseModel):
    records: list[dict] = Field(default_factory=list, max_length=MAX_NOTIFICATIONS)


def _bill_alerts(user_id: int) -> list[dict]:
    alerts = []
    for bill in insights.recurring_bills(user_id):
        if not 0 <= bill["days_left"] <= 3:
            continue
        alerts.append({
            "id": f"bill_{re.sub(r'[^a-z0-9]+', '_', bill['key'].lower())[:40]}_{bill['next_date']}",
            "userId": user_id,
            "type": "bill_due",
            "name": bill["name"],
            "category": bill["category"],
            "label": bill["kind"],
            "amount": bill["amount"],
            "dueDate": bill["next_date"],
            "daysLeft": bill["days_left"],
            "monthKey": bill["next_date"][:7],
            "status": "pending",
            "isWarning": False,
            "isRead": False,
            "createdAt": date.today().isoformat() + "T00:00:00",
        })
    return alerts


def _budget_alerts(user_id: int) -> list[dict]:
    month = date.today().strftime("%Y-%m")
    alerts = []
    for item in insights.budget_status(user_id):
        if item["pct"] < 90:
            continue
        over = item["pct"] > 100
        alerts.append({
            "id": f"budget_{re.sub(r'[^a-z0-9]+', '_', item['category'].lower())}_{month}",
            "userId": user_id,
            "type": "budget_alert",
            "category": item["category"],
            "name": item["category"],
            "label": "over budget" if over else "close to budget",
            "amount": item["spent"],
            "limit": item["limit"],
            "pct": item["pct"],
            "monthKey": month,
            "status": "warned" if over else "pending",
            "isWarning": over,
            "isRead": False,
            "createdAt": date.today().isoformat() + "T00:00:00",
        })
    return alerts


@router.get("/notifications")
def get_notifications(current_user: dict = Depends(get_current_user)):
    rows = db.execute(
        "SELECT notif_id, payload FROM user_notifications WHERE user_id=%s ORDER BY updated_at DESC",
        (current_user["id"],), fetch=True,
    ) or []
    records, known = [], set()
    for row in rows:
        try:
            record = json.loads(row["payload"])
        except ValueError:
            continue
        if isinstance(record, dict):
            record["id"] = row["notif_id"]
            record["userId"] = current_user["id"]
            records.append(record)
            known.add(row["notif_id"])
    # Budget alerts are created on the server from the latest statement + limits.
    fresh = [a for a in _budget_alerts(current_user["id"]) + _bill_alerts(current_user["id"]) if a["id"] not in known]
    if fresh:
        _upsert_notifications(current_user["id"], fresh)
        records = fresh + records
    return {"records": records}


def _upsert_notifications(user_id: int, records: list[dict]) -> None:
    with db.transaction() as cur:
        for record in records:
            notif_id = str(record.get("id") or "")[:80]
            payload = json.dumps(record, ensure_ascii=False)
            if not notif_id or len(payload) > 4000:
                continue
            cur.execute(
                "INSERT INTO user_notifications (user_id, notif_id, payload) VALUES (%s,%s,%s) "
                "ON DUPLICATE KEY UPDATE payload=VALUES(payload)",
                (user_id, notif_id, payload),
            )


@router.put("/notifications")
def replace_notifications(body: NotificationList, current_user: dict = Depends(get_current_user)):
    """Replace the user's saved reminders with the client's current list."""
    user_id = current_user["id"]
    records = [r for r in body.records if isinstance(r, dict) and r.get("id")]
    ids = [str(r["id"])[:80] for r in records]
    with db.transaction() as cur:
        if ids:
            placeholders = ",".join(["%s"] * len(ids))
            cur.execute(
                f"DELETE FROM user_notifications WHERE user_id=%s AND notif_id NOT IN ({placeholders})",
                (user_id, *ids),
            )
        else:
            cur.execute("DELETE FROM user_notifications WHERE user_id=%s", (user_id,))
    for record in records:
        record["userId"] = user_id
    _upsert_notifications(user_id, records)
    return {"saved": len(records)}


# ── Chat conversations ─────────────────────────────────────────────────────
class ChatMessageIn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(max_length=20000)
    file_name: str | None = Field(default=None, max_length=120)


class ConversationIn(BaseModel):
    title: str = Field(default="New chat", max_length=120)
    messages: list[ChatMessageIn] = Field(default_factory=list, max_length=120)


class ConversationPatch(BaseModel):
    title: str = Field(min_length=1, max_length=120)


def title_from(text: str) -> str:
    clean = " ".join((text or "").split())
    return (clean[:60] + "…") if len(clean) > 60 else (clean or "New chat")


def create_conversation(user_id: int, title: str) -> int:
    count = db.execute("SELECT COUNT(*) AS n FROM chat_conversations WHERE user_id=%s", (user_id,), fetch=True)
    if count and count[0]["n"] >= MAX_CONVERSATIONS:
        # Keep the newest; drop the oldest conversation to make room.
        db.execute(
            "DELETE FROM chat_conversations WHERE user_id=%s ORDER BY updated_at ASC LIMIT 1", (user_id,)
        )
    return db.execute("INSERT INTO chat_conversations (user_id, title) VALUES (%s,%s)",
                      (user_id, crypto.seal_text(title_from(title))))


def owned_conversation(conversation_id: int, user_id: int) -> dict:
    rows = db.execute(
        "SELECT id, title, created_at, updated_at FROM chat_conversations WHERE id=%s AND user_id=%s",
        (conversation_id, user_id), fetch=True,
    )
    if not rows:
        raise HTTPException(404, detail="Conversation not found.")
    row = dict(rows[0])
    row["title"] = crypto.open_plain(row["title"])
    return row


def add_message(conversation_id: int, role: str, content: str, file_name: str | None = None) -> None:
    db.execute(
        "INSERT INTO chat_messages (conversation_id, role, content, file_name) VALUES (%s,%s,%s,%s)",
        (conversation_id, role, crypto.seal_text(content[:20000]), (file_name or None) and file_name[:120]),
    )
    db.execute("UPDATE chat_conversations SET updated_at=CURRENT_TIMESTAMP WHERE id=%s", (conversation_id,))
    db.execute(
        "DELETE FROM chat_messages WHERE conversation_id=%s AND id NOT IN ("
        " SELECT id FROM (SELECT id FROM chat_messages WHERE conversation_id=%s ORDER BY id DESC LIMIT %s) keep)",
        (conversation_id, conversation_id, MAX_MESSAGES_PER_CONVERSATION),
    )


def drop_last_assistant(conversation_id: int) -> None:
    """Remove the newest answer (used when the user asks to regenerate it)."""
    db.execute(
        "DELETE FROM chat_messages WHERE conversation_id=%s AND role='assistant' AND id=("
        " SELECT id FROM (SELECT MAX(id) AS id FROM chat_messages WHERE conversation_id=%s) newest)",
        (conversation_id, conversation_id),
    )


def _conversation_payload(row: dict) -> dict:
    return {"id": row["id"], "title": row["title"],
            "updated_at": row["updated_at"].isoformat() if row.get("updated_at") else None}


@router.get("/chat/conversations")
def list_conversations(current_user: dict = Depends(get_current_user)):
    rows = db.execute(
        "SELECT id, title, updated_at FROM chat_conversations WHERE user_id=%s ORDER BY updated_at DESC, id DESC LIMIT 100",
        (current_user["id"],), fetch=True,
    ) or []
    return {"conversations": [_conversation_payload({**r, "title": crypto.open_plain(r["title"])}) for r in rows]}


@router.post("/chat/conversations")
def new_conversation(body: ConversationIn, current_user: dict = Depends(get_current_user)):
    """Create a conversation, optionally importing messages (from browser history)."""
    title = body.title if body.title != "New chat" or not body.messages else body.messages[0].content
    conversation_id = create_conversation(current_user["id"], title)
    for message in body.messages:
        if message.content.strip() or message.file_name:
            add_message(conversation_id, message.role, message.content, message.file_name)
    return _conversation_payload(owned_conversation(conversation_id, current_user["id"]))


@router.get("/chat/conversations/{conversation_id}")
def get_conversation(conversation_id: int, current_user: dict = Depends(get_current_user)):
    row = owned_conversation(conversation_id, current_user["id"])
    messages = db.execute(
        "SELECT role, content, file_name, created_at FROM chat_messages WHERE conversation_id=%s ORDER BY id",
        (conversation_id,), fetch=True,
    ) or []
    return {**_conversation_payload(row), "messages": [
        {"role": m["role"], "content": crypto.open_plain(m["content"]), "file": {"name": m["file_name"]} if m["file_name"] else None,
         "ts": m["created_at"].isoformat() if m.get("created_at") else None} for m in messages]}


@router.patch("/chat/conversations/{conversation_id}")
def rename_conversation(conversation_id: int, body: ConversationPatch, current_user: dict = Depends(get_current_user)):
    owned_conversation(conversation_id, current_user["id"])
    db.execute("UPDATE chat_conversations SET title=%s WHERE id=%s", (crypto.seal_text(body.title.strip()), conversation_id))
    return _conversation_payload(owned_conversation(conversation_id, current_user["id"]))


@router.delete("/chat/conversations/{conversation_id}")
def delete_conversation(conversation_id: int, current_user: dict = Depends(get_current_user)):
    owned_conversation(conversation_id, current_user["id"])
    db.execute("DELETE FROM chat_conversations WHERE id=%s", (conversation_id,))
    return {"deleted": True}


# ── Statements, insights, categories ───────────────────────────────────────
@router.get("/statements/history")
def statement_history(current_user: dict = Depends(get_current_user)):
    rows = db.execute(
        "SELECT id, uploaded_at, period_label, period_start, period_end, total_income, total_expense"
        f" FROM user_statements WHERE user_id=%s {insights.LATEST_FIRST} LIMIT 12",
        (current_user["id"],), fetch=True,
    ) or []
    return {"statements": [{
        "id": r["id"], "period_label": r["period_label"] or "",
        "uploaded_at": r["uploaded_at"].isoformat() if r.get("uploaded_at") else None,
        "period_start": r["period_start"].isoformat() if r.get("period_start") else None,
        "period_end": r["period_end"].isoformat() if r.get("period_end") else None,
        "total_income": float(r["total_income"] or 0), "total_expense": float(r["total_expense"] or 0),
    } for r in rows]}


@router.get("/insights/monthly")
def monthly(months: int = 6, current_user: dict = Depends(get_current_user)):
    return {"months": insights.monthly_totals(current_user["id"], max(1, min(24, months)))}


@router.get("/budget-status")
def budgets(current_user: dict = Depends(get_current_user)):
    return {"budgets": insights.budget_status(current_user["id"])}


NOISE = {"upi", "dr", "cr", "neft", "imps", "rtgs", "pos", "ach", "nach", "by", "to", "from", "transfer",
         "payment", "ref", "txn", "trf", "ecs", "mb", "ib", "inb", "debit", "credit", "card", "the", "and"}


def merchant_key(description: str) -> str:
    words = [w for w in re.split(r"[^a-z]+", (description or "").lower()) if len(w) >= 3 and w not in NOISE]
    return " ".join(words[:2])


def apply_rules(user_id: int, transactions: list[dict]) -> list[dict]:
    """Re-categorise transactions using the user's saved corrections."""
    rules = db.execute("SELECT pattern, category FROM category_rules WHERE user_id=%s", (user_id,), fetch=True) or []
    if not rules:
        return transactions
    parsed = [(set(r["pattern"].split()), r["category"]) for r in rules if r["pattern"]]
    for txn in transactions:
        words = set(re.split(r"[^a-z]+", str(txn.get("desc") or txn.get("description") or "").lower()))
        for pattern, category in parsed:
            if pattern and pattern <= words:
                txn["cat"] = category
                break
    return transactions


class CategoryFix(BaseModel):
    description: str = Field(min_length=1, max_length=300)
    category: str = Field(min_length=1, max_length=60)
    apply_to_similar: bool = True


@router.post("/transactions/category")
def fix_category(body: CategoryFix, current_user: dict = Depends(get_current_user)):
    user_id = current_user["id"]
    key = merchant_key(body.description)
    if body.apply_to_similar and key:
        db.execute(
            "INSERT INTO category_rules (user_id, pattern, category) VALUES (%s,%s,%s) "
            "ON DUPLICATE KEY UPDATE category=VALUES(category)",
            (user_id, key, body.category.strip()),
        )
    with db.transaction() as cur:
        cur.execute(
            f"SELECT id, transactions_json FROM user_statements WHERE user_id=%s {insights.LATEST_FIRST} LIMIT 1 FOR UPDATE",
            (user_id,),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(404, detail="No statement saved yet.")
        txns = [t for t in crypto.open_json(row["transactions_json"], []) if isinstance(t, dict)]
        changed = 0
        for txn in txns:
            desc = str(txn.get("desc") or "")
            same = desc == body.description
            similar = body.apply_to_similar and key and merchant_key(desc) == key
            if same or similar:
                txn["cat"] = body.category.strip()
                changed += 1
        totals: dict[str, float] = {}
        for txn in txns:
            amount = float(txn.get("amount") or 0)
            if amount < 0 or str(txn.get("type", "")).lower() == "debit":
                totals[txn.get("cat") or "Others"] = round(totals.get(txn.get("cat") or "Others", 0) + abs(amount), 2)
        cur.execute(
            "UPDATE user_statements SET transactions_json=%s, cat_totals_json=%s WHERE id=%s",
            (crypto.seal(json.dumps(txns)), json.dumps(totals), row["id"]),
        )
    # SMS, receipt and manual rows follow the same correction.
    manual = db.execute("SELECT id, description FROM manual_transactions WHERE user_id=%s", (user_id,), fetch=True) or []
    for m in manual:
        if m["description"] == body.description or (body.apply_to_similar and key and merchant_key(m["description"]) == key):
            db.execute("UPDATE manual_transactions SET category=%s WHERE id=%s", (body.category.strip(), m["id"]))
            changed += 1
    return {"updated": changed, "rule": key if body.apply_to_similar else None}


# ── Account: export and delete ──────────────────────────────────────────────
def _json_or_raw(value):
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return value


@router.get("/account/export")
def export_account(request: Request, current_user: dict = Depends(get_current_user)):
    from .security import log_event, require_recent_auth  # local import: security imports auth
    user_id = current_user["id"]
    # Everything Finace knows in one file: only after "confirm it's you".
    require_recent_auth(request, user_id)
    log_event(user_id, "data_export", request)

    def rows(sql: str) -> list[dict]:
        return db.execute(sql, (user_id,), fetch=True) or []

    data = {
        "exported_at": date.today().isoformat(),
        "user": rows("SELECT id, full_name, email, dob, created_at FROM users WHERE id=%s"),
        "profile": rows("SELECT monthly_income, monthly_expense, gender, work_field, has_insurance, emergency_fund FROM user_profiles WHERE user_id=%s"),
        "statements": rows("SELECT uploaded_at, period_label, total_income, total_expense, transactions_json FROM user_statements WHERE user_id=%s"),
        "budgets": rows("SELECT category, amount FROM user_budgets WHERE user_id=%s"),
        "goals": rows("SELECT name, target, saved FROM user_goals WHERE user_id=%s"),
        "assets_and_liabilities": rows("SELECT entry_type, category, name, current_value, raw_meta, start_date, end_date FROM assets_liabilities WHERE user_id=%s"),
        "suggestions": rows("SELECT suggestion_text, suggestion_type, created_at FROM user_suggestions WHERE user_id=%s"),
        "income_sources": rows("SELECT source_name, monthly_amount FROM user_income_sources WHERE user_id=%s"),
        "chat": rows("SELECT c.title, m.role, m.content, m.created_at FROM chat_conversations c JOIN chat_messages m ON m.conversation_id=c.id WHERE c.user_id=%s ORDER BY c.id, m.id"),
        "reminders": rows("SELECT payload FROM user_notifications WHERE user_id=%s ORDER BY updated_at DESC"),
        "net_worth_history": rows("SELECT snapshot_date, total_assets, total_liabilities, net_worth FROM networth_snapshots WHERE user_id=%s ORDER BY snapshot_date"),
        "category_rules": rows("SELECT pattern, category FROM category_rules WHERE user_id=%s"),
    }
    data["reminders"] = [_json_or_raw(r["payload"]) for r in data["reminders"]]
    for message in data["chat"]:
        message["title"] = crypto.open_plain(message["title"])
        message["content"] = crypto.open_plain(message["content"])
    for statement in data["statements"]:
        try:
            statement["transactions"] = crypto.open_json(statement.pop("transactions_json"), [])
        except ValueError:
            statement["transactions"] = []
    for item in data["assets_and_liabilities"]:
        try:
            item["raw_meta"] = json.loads(item["raw_meta"] or "{}")
        except ValueError:
            pass
    body = json.loads(json.dumps(data, default=str))
    return JSONResponse(body, headers={"Content-Disposition": 'attachment; filename="finace-my-data.json"'})


class DeleteAccount(BaseModel):
    password: str = Field(default="", max_length=128)
    confirm: str = Field(max_length=20)


@router.post("/account/delete")
def delete_account(body: DeleteAccount, response: Response, request: Request,
                   current_user: dict = Depends(get_current_user)):
    from .main import verify_password  # local import avoids a cycle at module load

    if body.confirm.strip().upper() != "DELETE":
        raise HTTPException(400, detail='Type DELETE to confirm.')
    user_id = current_user["id"]
    rows = db.execute("SELECT email, password_hash, auth_provider FROM users WHERE id=%s", (user_id,), fetch=True)
    if not rows:
        raise HTTPException(404, detail="Account not found.")
    from .security import has_recent_auth, reauth_required  # local import: security imports auth
    if not has_recent_auth(request, user_id):
        if (rows[0].get("auth_provider") or "password") == "google":
            raise reauth_required()  # Google accounts confirm with an emailed code
        if not verify_password(body.password, rows[0]["password_hash"]):
            raise HTTPException(403, detail="That password is not correct.")
    email = rows[0]["email"]
    try:
        from .extras import leave_household
        leave_household(current_user)  # hands the household to another member instead of deleting it
    except Exception:
        pass
    with db.transaction() as cur:
        # Tables without a foreign key to users are cleared explicitly.
        cur.execute("DELETE FROM assets_liabilities WHERE user_id=%s", (user_id,))
        cur.execute("DELETE FROM user_statements WHERE user_id=%s", (user_id,))
        cur.execute("DELETE FROM ai_usage WHERE user_id=%s", (user_id,))
        cur.execute("DELETE FROM password_reset_tokens WHERE user_id=%s", (user_id,))
        cur.execute("DELETE FROM otp_tokens WHERE email=%s", (email,))
        cur.execute("DELETE FROM users WHERE id=%s", (user_id,))  # cascades to everything else
    sessions.clear_cookies(response)
    return {"deleted": True}
