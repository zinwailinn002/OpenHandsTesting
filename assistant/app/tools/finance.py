"""Expense / income tracking tools."""

from datetime import datetime

from ..config import CURRENCY, TIMEZONE
from ..db import connect, rows_to_dicts
from .registry import tool


def _today() -> str:
    return datetime.now(TIMEZONE).date().isoformat()


@tool(
    "add_transaction",
    f"Record money spent (expense) or received (income). Amounts are in {CURRENCY} "
    "unless the user says otherwise (then mention the currency in description).",
    {
        "kind": {"type": "string", "enum": ["expense", "income"]},
        "amount": {"type": "number"},
        "category": {
            "type": "string",
            "description": "e.g. food, transport, shopping, bills, health, salary, other",
        },
        "description": {"type": "string"},
        "date": {"type": "string", "description": "YYYY-MM-DD, default today"},
    },
    ["kind", "amount", "category"],
)
def add_transaction(kind: str, amount: float, category: str,
                    description: str = "", date: str | None = None):
    if amount <= 0:
        return {"error": "Amount must be positive."}
    with connect() as c:
        cur = c.execute(
            "INSERT INTO transactions (kind, amount, category, description, date, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (kind, amount, category.lower().strip(), description, date or _today(),
             datetime.now(TIMEZONE).isoformat(timespec="seconds")),
        )
        return {"ok": True, "id": cur.lastrowid}


@tool(
    "list_transactions",
    "List transactions between two dates (inclusive), newest first.",
    {
        "start_date": {"type": "string", "description": "YYYY-MM-DD"},
        "end_date": {"type": "string", "description": "YYYY-MM-DD"},
        "kind": {"type": "string", "enum": ["expense", "income"]},
        "category": {"type": "string"},
        "limit": {"type": "integer", "default": 50},
    },
)
def list_transactions(start_date: str = "0000-01-01", end_date: str = "9999-12-31",
                      kind: str | None = None, category: str | None = None, limit: int = 50):
    sql = "SELECT * FROM transactions WHERE date BETWEEN ? AND ?"
    params: list = [start_date, end_date]
    if kind:
        sql += " AND kind = ?"
        params.append(kind)
    if category:
        sql += " AND category = ?"
        params.append(category.lower().strip())
    sql += " ORDER BY date DESC, id DESC LIMIT ?"
    params.append(limit)
    with connect() as c:
        return rows_to_dicts(c.execute(sql, params).fetchall())


@tool(
    "finance_summary",
    "Totals of income and expenses between two dates, with expenses broken down by category.",
    {
        "start_date": {"type": "string", "description": "YYYY-MM-DD"},
        "end_date": {"type": "string", "description": "YYYY-MM-DD"},
    },
    ["start_date", "end_date"],
)
def finance_summary(start_date: str, end_date: str):
    with connect() as c:
        totals = {
            r["kind"]: r["total"]
            for r in c.execute(
                "SELECT kind, SUM(amount) AS total FROM transactions "
                "WHERE date BETWEEN ? AND ? GROUP BY kind",
                (start_date, end_date),
            )
        }
        by_cat = rows_to_dicts(c.execute(
            "SELECT category, SUM(amount) AS total, COUNT(*) AS count FROM transactions "
            "WHERE kind = 'expense' AND date BETWEEN ? AND ? "
            "GROUP BY category ORDER BY total DESC",
            (start_date, end_date),
        ).fetchall())
    income = totals.get("income", 0) or 0
    expense = totals.get("expense", 0) or 0
    return {
        "currency": CURRENCY,
        "income": income,
        "expense": expense,
        "balance": income - expense,
        "expenses_by_category": by_cat,
    }


@tool(
    "delete_transaction",
    "Delete a transaction by id (e.g. when the user says an entry was wrong).",
    {"id": {"type": "integer"}},
    ["id"],
)
def delete_transaction(id: int):
    with connect() as c:
        n = c.execute("DELETE FROM transactions WHERE id = ?", (id,)).rowcount
    return {"ok": n > 0}
