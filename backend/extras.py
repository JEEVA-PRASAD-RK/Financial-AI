"""Engagement features built on the user's own data.

* /insights/pulse, /insights/bills, /insights/forecast  (Home "money pulse")
* /household ...            shared household budgets (create, join by code)
* /settings                 per-user preferences (weekly email)
* /reports/weekly/preview   send this week's money summary now
* /reports/monthly.pdf      one-page monthly report
* weekly_loop()             sends the weekly summary every Monday morning
"""

from __future__ import annotations

import asyncio
import functools
import html
import io
import logging
import secrets
import sys
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import db, insights, llm
from .auth import get_current_user
from .checks import Words
from .limits import WindowLimiter
from .rupees import inr

logger = logging.getLogger(__name__)
router = APIRouter()

PREVIEW_LIMIT = WindowLimiter("weekly_preview", 3, 86400, "You can send yourself 3 previews a day.")
REPORT_LIMIT = WindowLimiter("monthly_pdf", 30, 3600, "Too many reports at once. Try again in a little while.")


def _first_name(user: dict) -> str:
    return (user.get("full_name") or "").split(" ")[0]


def _inr(value) -> str:
    try:
        return inr(float(value))
    except (TypeError, ValueError):
        return "₹0"


# ── Insights ────────────────────────────────────────────────────────────────
@router.get("/insights/pulse")
def pulse(current_user: dict = Depends(get_current_user)):
    return insights.money_pulse(current_user["id"], _first_name(current_user))


@router.get("/insights/bills")
def bills(current_user: dict = Depends(get_current_user)):
    return {"bills": insights.recurring_bills(current_user["id"])}


@router.get("/insights/forecast")
def forecast(current_user: dict = Depends(get_current_user)):
    return {"forecast": insights.spending_forecast(current_user["id"])}


# ── Household budgets ───────────────────────────────────────────────────────
class HouseholdIn(BaseModel):
    name: Words = Field(min_length=1, max_length=60)


class JoinIn(BaseModel):
    code: str = Field(min_length=4, max_length=12)


class BudgetIn(BaseModel):
    category: Words = Field(min_length=1, max_length=100)
    amount: float = Field(ge=0, le=db.MAX_AMOUNT)


class BudgetsIn(BaseModel):
    budgets: list[BudgetIn] = Field(default_factory=list, max_length=40)


def _new_code() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I
    return "".join(secrets.choice(alphabet) for _ in range(8))


def _membership(user_id: int) -> dict | None:
    rows = db.execute(
        "SELECT h.id, h.name, h.owner_id, h.invite_code, m.role FROM household_members m "
        "JOIN households h ON h.id = m.household_id WHERE m.user_id=%s",
        (user_id,), fetch=True,
    )
    return rows[0] if rows else None


def household_view(user_id: int) -> dict:
    home = _membership(user_id)
    if not home:
        return {"household": None}
    members = db.execute(
        "SELECT u.id, u.full_name, m.role FROM household_members m JOIN users u ON u.id = m.user_id "
        "WHERE m.household_id=%s ORDER BY m.joined_at",
        (home["id"],), fetch=True,
    ) or []
    budgets = {r["category"]: float(r["amount"] or 0) for r in (db.execute(
        "SELECT category, amount FROM household_budgets WHERE household_id=%s", (home["id"],), fetch=True) or [])}
    is_owner = home["owner_id"] == user_id
    spent: dict[str, float] = {}
    member_view = []
    # Everyone is counted over the same month, whoever recorded something last.
    histories = {m["id"]: insights.all_transactions(m["id"]) for m in members}
    month = insights.current_month([t for txns in histories.values() for t in txns])
    for m in members:
        totals = insights.category_totals(histories[m["id"]], month) if month else {}
        for cat, value in totals.items():
            spent[cat] = spent.get(cat, 0.0) + float(value or 0)
        # Members see each other's total only, never individual transactions.
        member_view.append({"name": (m["full_name"] or "Member").split(" ")[0], "role": m["role"],
                            "is_you": m["id"] == user_id, "spent": round(sum(totals.values()), 2),
                            # Only the owner can remove people, so only the owner is told who is who.
                            **({"id": m["id"]} if is_owner and m["id"] != user_id else {})})
    categories = sorted(set(budgets) | {c for c, v in spent.items() if v > 0}, key=lambda c: -spent.get(c, 0))
    rows = [{"category": c, "limit": budgets.get(c, 0.0), "spent": round(spent.get(c, 0.0), 2),
             "pct": round(spent.get(c, 0.0) / budgets[c] * 100) if budgets.get(c) else None} for c in categories]
    return {"household": {
        "name": home["name"], "is_owner": is_owner, "invite_code": home["invite_code"] if is_owner else None,
        "members": member_view, "budgets": rows, "month": month,
        "total_limit": round(sum(budgets.values()), 2), "total_spent": round(sum(spent.values()), 2),
        "budgeted_spent": round(sum(spent.get(c, 0.0) for c in budgets), 2),
    }}


@router.get("/household")
def get_household(current_user: dict = Depends(get_current_user)):
    return household_view(current_user["id"])


@router.post("/household")
def create_household(body: HouseholdIn, current_user: dict = Depends(get_current_user)):
    if _membership(current_user["id"]):
        raise HTTPException(409, detail="You're already in a household. Leave it first.")
    with db.transaction() as cur:
        cur.execute("INSERT INTO households (name, owner_id, invite_code) VALUES (%s,%s,%s)",
                    (body.name.strip(), current_user["id"], _new_code()))
        household_id = cur.lastrowid
        cur.execute("INSERT INTO household_members (household_id, user_id, role) VALUES (%s,%s,'owner')",
                    (household_id, current_user["id"]))
    return household_view(current_user["id"])


@router.post("/household/join")
def join_household(body: JoinIn, current_user: dict = Depends(get_current_user)):
    if _membership(current_user["id"]):
        raise HTTPException(409, detail="You're already in a household. Leave it first.")
    rows = db.execute("SELECT id FROM households WHERE invite_code=%s", (body.code.strip().upper(),), fetch=True)
    if not rows:
        raise HTTPException(404, detail="No household has that invite code.")
    count = db.execute("SELECT COUNT(*) AS n FROM household_members WHERE household_id=%s", (rows[0]["id"],), fetch=True)
    if count and count[0]["n"] >= 8:
        raise HTTPException(409, detail="That household is full (8 people).")
    db.execute("INSERT INTO household_members (household_id, user_id, role) VALUES (%s,%s,'member')",
               (rows[0]["id"], current_user["id"]))
    return household_view(current_user["id"])


@router.delete("/household/members/{member_id}")
def remove_member(member_id: int, current_user: dict = Depends(get_current_user)):
    """The owner removes someone. The invite code changes too, or they could walk back in."""
    home = _membership(current_user["id"])
    if not home or home["owner_id"] != current_user["id"]:
        raise HTTPException(403, detail="Only the household owner can remove people.")
    if member_id == current_user["id"]:
        raise HTTPException(400, detail="To leave the household yourself, use Leave.")
    with db.transaction() as cur:
        cur.execute("DELETE FROM household_members WHERE household_id=%s AND user_id=%s", (home["id"], member_id))
        if cur.rowcount != 1:
            raise HTTPException(404, detail="That person isn't in your household.")
        cur.execute("UPDATE households SET invite_code=%s WHERE id=%s", (_new_code(), home["id"]))
    return household_view(current_user["id"])


@router.post("/household/leave")
def leave_household(current_user: dict = Depends(get_current_user)):
    home = _membership(current_user["id"])
    if not home:
        return {"household": None}
    with db.transaction() as cur:
        cur.execute("DELETE FROM household_members WHERE household_id=%s AND user_id=%s", (home["id"], current_user["id"]))
        cur.execute("SELECT user_id FROM household_members WHERE household_id=%s ORDER BY joined_at LIMIT 1", (home["id"],))
        heir = cur.fetchone()
        if heir is None:
            cur.execute("DELETE FROM households WHERE id=%s", (home["id"],))
        elif home["owner_id"] == current_user["id"]:
            cur.execute("UPDATE households SET owner_id=%s WHERE id=%s", (heir["user_id"], home["id"]))
            cur.execute("UPDATE household_members SET role='owner' WHERE household_id=%s AND user_id=%s",
                        (home["id"], heir["user_id"]))
    return {"household": None}


@router.put("/household/budgets")
def set_household_budgets(body: BudgetsIn, current_user: dict = Depends(get_current_user)):
    home = _membership(current_user["id"])
    if not home:
        raise HTTPException(404, detail="Create or join a household first.")
    with db.transaction() as cur:
        cur.execute("DELETE FROM household_budgets WHERE household_id=%s", (home["id"],))
        for b in body.budgets:
            if b.amount > 0:
                cur.execute("INSERT INTO household_budgets (household_id, category, amount) VALUES (%s,%s,%s) "
                            "ON DUPLICATE KEY UPDATE amount=VALUES(amount)",
                            (home["id"], b.category.strip(), round(b.amount, 2)))
    return household_view(current_user["id"])


@router.post("/household/invite/regenerate")
def regenerate_code(current_user: dict = Depends(get_current_user)):
    home = _membership(current_user["id"])
    if not home or home["owner_id"] != current_user["id"]:
        raise HTTPException(403, detail="Only the household owner can change the invite code.")
    db.execute("UPDATE households SET invite_code=%s WHERE id=%s", (_new_code(), home["id"]))
    return household_view(current_user["id"])


# ── Settings ────────────────────────────────────────────────────────────────
class SettingsIn(BaseModel):
    weekly_summary: bool


def get_settings(user_id: int) -> dict:
    rows = db.execute("SELECT weekly_summary, last_weekly_sent FROM user_settings WHERE user_id=%s", (user_id,), fetch=True)
    row = rows[0] if rows else {}
    return {"weekly_summary": bool(row.get("weekly_summary")),
            "last_weekly_sent": row["last_weekly_sent"].isoformat() if row.get("last_weekly_sent") else None}


@router.get("/settings")
def read_settings(current_user: dict = Depends(get_current_user)):
    return get_settings(current_user["id"])


@router.put("/settings")
def save_settings(body: SettingsIn, current_user: dict = Depends(get_current_user)):
    db.execute("INSERT INTO user_settings (user_id, weekly_summary) VALUES (%s,%s) "
               "ON DUPLICATE KEY UPDATE weekly_summary=VALUES(weekly_summary)",
               (current_user["id"], int(body.weekly_summary)))
    return get_settings(current_user["id"])


# ── Weekly money summary (email) ────────────────────────────────────────────
def weekly_facts(user_id: int) -> dict:
    p = insights.money_pulse(user_id)
    bills = [b for b in insights.recurring_bills(user_id) if b["days_left"] <= 7]
    goals = db.execute("SELECT name, target, saved FROM user_goals WHERE user_id=%s ORDER BY sort_order LIMIT 3",
                       (user_id,), fetch=True) or []
    top = sorted(insights.month_category_totals(user_id).items(), key=lambda kv: -kv[1])[:3]
    return {"pulse": p, "bills": bills, "goals": goals, "top": top}


async def ai_take(user_id: int, facts: dict) -> str:
    """Two or three friendly sentences from the AI; empty if AI is unavailable."""
    context = insights.financial_context(user_id)
    if not context.strip():
        return ""
    messages = [
        {"role": "system", "content": "You are Finace, a friendly Indian personal-finance coach. Write 2-3 short sentences "
                                      "for a weekly email: one honest observation and one specific, doable action for this "
                                      "week. Use ₹ and the user's numbers. No greetings, no lists, no disclaimers."},
        {"role": "user", "content": context},
    ]
    usage: dict = {}
    try:
        text = await llm.chat(messages, model=llm.MODEL_FAST, usage=usage, temperature=0.4)
    except Exception:
        logger.info("Weekly summary: AI take skipped.")
        return ""
    try:
        await run_in_threadpool(llm.record_usage, user_id, usage)
    except Exception:
        pass
    return text.strip()[:700]


def weekly_email_html(name: str, facts: dict, take: str) -> str:
    p = facts["pulse"]
    esc = html.escape
    rows = "".join(
        f"<tr><td style='padding:6px 0;color:#444c5a'>{esc(c)}</td><td style='padding:6px 0;text-align:right;font-weight:600'>{_inr(v)}</td></tr>"
        for c, v in facts["top"])
    cards = "".join(
        f"<div style='padding:12px 14px;border:1px solid #e3e6ec;border-radius:12px;margin:8px 0'>"
        f"<div style='font-weight:600;color:#14181f'>{esc(c['icon'])} {esc(c['title'])}</div>"
        f"<div style='color:#526174;font-size:13px;margin-top:3px'>{esc(c['body'])}</div></div>" for c in p["cards"])
    bills = "".join(f"<li>{esc(b['name'])}: {_inr(b['amount'])} on {esc(b['next_date'])}</li>" for b in facts["bills"])
    goals = "".join(
        f"<li>{esc(g['name'])}: {_inr(g['saved'])} of {_inr(g['target'])}</li>" for g in facts["goals"])
    return f"""<!DOCTYPE html><html><body style="margin:0;background:#f3f4f8;font-family:Inter,Segoe UI,sans-serif">
<div style="max-width:560px;margin:auto;padding:24px">
  <div style="background:linear-gradient(135deg,#1b1f3a,#4f46e5);color:#fff;border-radius:18px;padding:26px">
    <div style="font-size:13px;opacity:.8;letter-spacing:.12em">FINACE · YOUR WEEK</div>
    <div style="font-size:24px;font-weight:700;margin-top:6px">Hi {esc(name or 'there')}, here's your money pulse</div>
    <div style="margin-top:16px;font-size:14px;opacity:.9">This month so far</div>
    <div style="font-size:30px;font-weight:800">{_inr(p['net'])} net</div>
    <div style="font-size:13px;opacity:.85">{_inr(p['income'])} in · {_inr(p['spent'])} out</div>
  </div>
  {f"<div style='background:#fff;border-radius:14px;padding:16px 18px;margin-top:14px;color:#14181f;line-height:1.55'>{esc(take)}</div>" if take else ""}
  <div style="background:#fff;border-radius:14px;padding:16px 18px;margin-top:14px">{cards}</div>
  {f"<div style='background:#fff;border-radius:14px;padding:16px 18px;margin-top:14px'><div style='font-weight:700'>Top spending</div><table style='width:100%;font-size:14px'>{rows}</table></div>" if rows else ""}
  {f"<div style='background:#fff;border-radius:14px;padding:16px 18px;margin-top:14px'><div style='font-weight:700'>Bills this week</div><ul style='padding-left:18px;color:#444c5a'>{bills}</ul></div>" if bills else ""}
  {f"<div style='background:#fff;border-radius:14px;padding:16px 18px;margin-top:14px'><div style='font-weight:700'>Goals</div><ul style='padding-left:18px;color:#444c5a'>{goals}</ul></div>" if goals else ""}
  <p style="color:#8d96a5;font-size:12px;text-align:center;margin-top:18px">You get this because weekly summaries are on in your Finace profile. Turn them off any time under Profile &gt; Notifications.</p>
</div></body></html>"""


def app_mailer():
    """The API's mail sender; in the separate jobs process, which never loads the API, its own."""
    main = sys.modules.get("backend.main")
    return main.mailer if main else _own_mailer()


@functools.lru_cache(maxsize=1)
def _own_mailer():
    from .config import create_mailer
    return create_mailer()


async def send_weekly(user: dict, mark_sent: bool = True) -> dict:
    from fastapi_mail import MessageSchema, MessageType

    mailer = app_mailer()
    facts = await run_in_threadpool(weekly_facts, user["id"])
    take = await ai_take(user["id"], facts)
    body = weekly_email_html(_first_name(user), facts, take)
    if mailer is None:
        raise HTTPException(503, detail="Email isn't set up on the server yet.")
    await mailer.send_message(MessageSchema(subject="Your Finace week: money pulse", recipients=[user["email"]],
                                            body=body, subtype=MessageType.html))
    if mark_sent:
        await run_in_threadpool(db.execute,
                                "INSERT INTO user_settings (user_id, last_weekly_sent) VALUES (%s, NOW()) "
                                "ON DUPLICATE KEY UPDATE last_weekly_sent=NOW()", (user["id"],))
    return {"sent": True, "summary": take, "cards": facts["pulse"]["cards"]}


@router.post("/reports/weekly/preview")
async def weekly_preview(current_user: dict = Depends(get_current_user)):
    PREVIEW_LIMIT.hit(f"user:{current_user['id']}")
    return await send_weekly(current_user, mark_sent=False)


async def weekly_loop(stop: asyncio.Event) -> None:
    """Every hour: on Monday from 9:00, send summaries that are due (one worker at a time)."""
    while not stop.is_set():
        try:
            now = datetime.now()
            if now.weekday() == 0 and now.hour >= 9:
                await run_weekly_batch()
        except Exception:
            logger.exception("Weekly summary run failed.")
        try:
            await asyncio.wait_for(stop.wait(), timeout=3600)
        except asyncio.TimeoutError:
            pass


async def run_weekly_batch() -> int:
    def due_users():
        with db.connection() as conn:
            cur = conn.cursor(dictionary=True)
            cur.execute("SELECT GET_LOCK('finace_weekly_summary', 0) AS got")
            if not (cur.fetchone() or {}).get("got"):
                return None
            try:
                cur.execute(
                    "SELECT u.id, u.email, u.full_name FROM user_settings s JOIN users u ON u.id = s.user_id "
                    "WHERE s.weekly_summary=1 AND u.is_verified=1 AND "
                    "(s.last_weekly_sent IS NULL OR s.last_weekly_sent < %s) LIMIT 500",
                    (datetime.now() - timedelta(days=6),),
                )
                return cur.fetchall()
            finally:
                cur.execute("SELECT RELEASE_LOCK('finace_weekly_summary')")
                cur.fetchall()

    users = await run_in_threadpool(due_users)
    sent = 0
    for user in users or []:
        try:
            await send_weekly(user)
            sent += 1
        except Exception as exc:
            logger.warning("Weekly summary not sent to user %s (%s).", user["id"], type(exc).__name__)
    if sent:
        logger.info("Sent %s weekly summaries.", sent)
    return sent


# ── Monthly PDF report ──────────────────────────────────────────────────────
def _month_bounds(month: str | None, txns: list[dict]) -> tuple[int, int]:
    if month:
        try:
            y, m = (int(x) for x in month.split("-"))
            date(y, m, 1)
            return y, m
        except ValueError:
            raise HTTPException(400, detail="Month must look like 2026-11.") from None
    last = max((t["date"] for t in txns), default=date.today())
    return last.year, last.month


def build_monthly_pdf(user: dict, month: str | None) -> tuple[bytes, str]:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    def money(v) -> str:  # reportlab's built-in fonts have no ₹ glyph
        return inr(v).replace("₹", "Rs ")

    txns = insights.all_transactions(user["id"])
    year, mon = _month_bounds(month, txns)
    label = date(year, mon, 1).strftime("%B %Y")
    rows = [t for t in txns if t["date"].year == year and t["date"].month == mon]
    income = sum(t["amount"] for t in rows if t["amount"] > 0)
    spent = sum(-t["amount"] for t in rows if t["amount"] < 0)
    cats: dict[str, float] = {}
    for t in rows:
        if t["amount"] < 0:
            cats[t["cat"]] = cats.get(t["cat"], 0) - t["amount"]
    budgets = {b["category"]: b["limit"] for b in insights.budget_status(user["id"], txns)}
    goals = db.execute("SELECT name, target, saved, target_date FROM user_goals WHERE user_id=%s ORDER BY sort_order",
                       (user["id"],), fetch=True) or []
    bills = insights.recurring_bills(user["id"], txns=txns)

    accent = colors.HexColor("#4F46E5")
    ink = colors.HexColor("#14181F")
    muted = colors.HexColor("#526174")
    line = colors.HexColor("#E3E6EC")
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=22, leading=27, textColor=ink, alignment=0, spaceAfter=4)
    sub = ParagraphStyle("sub", parent=styles["Normal"], fontSize=10, textColor=muted)
    h2 = ParagraphStyle("h2", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=13, textColor=ink, spaceBefore=12, spaceAfter=4)
    body = ParagraphStyle("body", parent=styles["Normal"], fontSize=9.5, textColor=ink, leading=13)

    def table(data, widths, header=True, left_cols=1):
        t = Table(data, colWidths=widths, hAlign="LEFT", repeatRows=1 if header else 0)
        style = [("FONT", (0, 0), (-1, -1), "Helvetica", 9.5), ("TEXTCOLOR", (0, 0), (-1, -1), ink),
                 ("LINEBELOW", (0, 0), (-1, -1), 0.4, line), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                 ("TOPPADDING", (0, 0), (-1, -1), 4), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                 ("ALIGN", (left_cols, 0), (-1, -1), "RIGHT")]
        if header:
            style += [("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 9), ("TEXTCOLOR", (0, 0), (-1, 0), muted)]
        t.setStyle(TableStyle(style))
        return t

    story = [Paragraph("Finace monthly report", h1),
             Paragraph(f"{html.escape(user.get('full_name') or '')} · {label} · generated {date.today():%d %b %Y}", sub),
             Spacer(1, 10)]
    rate = f"{round((income - spent) / income * 100)}%" if income else "-"
    summary = Table([["Money in", "Money out", "Net", "Savings rate"],
                     [money(income), money(spent), money(income - spent), rate]],
                    colWidths=[44 * mm] * 4, hAlign="LEFT")
    summary.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F3F4FB")), ("BOX", (0, 0), (-1, -1), 0.6, line),
        ("FONT", (0, 0), (-1, 0), "Helvetica", 8.5), ("TEXTCOLOR", (0, 0), (-1, 0), muted),
        ("FONT", (0, 1), (-1, 1), "Helvetica-Bold", 14), ("TEXTCOLOR", (0, 1), (-1, 1), ink),
        ("TEXTCOLOR", (2, 1), (2, 1), accent), ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LEFTPADDING", (0, 0), (-1, -1), 10)]))
    story.append(summary)
    if not rows:
        story += [Spacer(1, 12), Paragraph("No transactions saved for this month yet. Add a bank statement on the Dashboard.", body)]

    if cats:
        story.append(Paragraph("Where the money went", h2))
        data = [["Category", "Spent", "Share", "Budget"]]
        for cat, value in sorted(cats.items(), key=lambda kv: -kv[1]):
            limit = budgets.get(cat)
            data.append([cat, money(value), f"{round(value / spent * 100)}%" if spent else "-",
                         f"{money(limit)} ({round(value / limit * 100)}%)" if limit else "-"])
        story.append(table(data, [62 * mm, 36 * mm, 24 * mm, 54 * mm]))

    if rows:
        story.append(Paragraph("Largest transactions", h2))
        data = [["Date", "Description", "Category", "Amount"]]
        for t in sorted(rows, key=lambda t: -abs(t["amount"]))[:8]:
            data.append([t["date"].strftime("%d %b"), Paragraph(html.escape(t["desc"][:70]), body), t["cat"],
                         ("+" if t["amount"] > 0 else "-") + money(abs(t["amount"]))])
        story.append(table(data, [20 * mm, 82 * mm, 38 * mm, 36 * mm], left_cols=2))

    if bills:
        data = [["Name", "Amount", "Next due"]] + [[b["name"], money(b["amount"]), b["next_date"]] for b in bills[:10]]
        story.append(KeepTogether([Paragraph("Bills and subscriptions", h2), table(data, [90 * mm, 40 * mm, 46 * mm])]))

    if goals:
        data = [["Goal", "Saved", "Target", "Plan"]]
        for g in goals:
            plan = insights.goal_plan(float(g["target"] or 0), float(g["saved"] or 0), g.get("target_date"))
            note = "Reached" if plan["done"] else (f"{money(plan['monthly'])}/month" if plan.get("monthly") else "-")
            data.append([g["name"], money(g["saved"]), money(g["target"]), note])
        story.append(KeepTogether([Paragraph("Savings goals", h2), table(data, [70 * mm, 34 * mm, 34 * mm, 38 * mm])]))

    story += [Spacer(1, 16), Paragraph("Figures come from the statements you uploaded to Finace. "
                                       "Finace is not a licensed financial adviser.", sub)]
    buffer = io.BytesIO()
    SimpleDocTemplate(buffer, pagesize=A4, leftMargin=17 * mm, rightMargin=17 * mm, topMargin=16 * mm,
                      bottomMargin=16 * mm, title=f"Finace report {label}", author="Finace").build(story)
    return buffer.getvalue(), f"finace-report-{year}-{mon:02d}.pdf"


@router.get("/reports/monthly.pdf")
def monthly_pdf(month: str | None = Query(default=None, max_length=7), current_user: dict = Depends(get_current_user)):
    REPORT_LIMIT.hit(f"user:{current_user['id']}")
    pdf, filename = build_monthly_pdf(current_user, month)
    return StreamingResponse(io.BytesIO(pdf), media_type="application/pdf",
                             headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/reports/months")
def report_months(current_user: dict = Depends(get_current_user)):
    months = sorted({f"{t['date'].year}-{t['date'].month:02d}" for t in insights.all_transactions(current_user["id"])},
                    reverse=True)
    return {"months": months}
