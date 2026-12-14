"""Reads a bank statement in any common file and checks itself against the bank.

PDF, Excel (.xlsx and .xls), CSV, text, and the web pages some banks save as
".xls" all become one grid of rows and columns. The heading row says which
column is which; the running balance then proves the result:

    read(data, filename) → {transactions, totals, bank, trust, layout}

* trust: did every balance fit? If not, which rows need a look?
* layout: the heading, a few rows and the columns used, so a person can say
  "no, *this* column is the withdrawal". Finace remembers that per bank
  layout (statement_layouts) and uses it next time.

A PDF is read in up to four ways (the bank's own reader, words by their place
on the page, ruled tables, plain lines). The one whose balances fit best wins.
"""

from __future__ import annotations

import csv
import hashlib
import io
import logging
import os
import re
import tempfile
import zipfile
from datetime import date, datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable

from . import bank_parser as bp

logger = logging.getLogger(__name__)

MAX_BYTES = 10 * 1024 * 1024
MAX_PAGES = 200
MAX_ROWS = 20_000
MAX_COLUMNS = 40
MAX_UNZIPPED = 120 * 1024 * 1024
HEADER_LIMIT = 60  # exports put the address and account details above the rows
MAX_DOUBTFUL = 50
KINDS = {".pdf": "pdf", ".xlsx": "xlsx", ".xlsm": "xlsx", ".xls": "xls", ".csv": "csv", ".tsv": "csv", ".txt": "txt"}
Progress = Callable[[int, int], None]


class CantRead(Exception):
    """A reason the person can act on."""


# ── Files → grids ───────────────────────────────────────────────────────────
def kind_of(data: bytes, filename: str) -> str:
    """What the file really is; banks often name a web page or a text file ".xls"."""
    if data.startswith(b"%PDF"):
        return "pdf"
    if data.startswith(b"PK\x03\x04"):
        return "xlsx"
    if data.startswith(b"\xd0\xcf\x11\xe0"):
        return "xls"
    head = data[:4000].lstrip(b"\xef\xbb\xbf \r\n\t").lower()
    if head.startswith(b"<") and re.search(rb"<(?:html|table|tr|workbook|\?xml|!doctype)", head):
        return "html"
    suffix = Path(filename or "").suffix.lower()
    if suffix == ".pdf":
        raise CantRead("That file isn't a real PDF. Download the statement from your bank again.")
    if b"\x00" in data[:4000] and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise CantRead("Finace can't read this kind of file. Use a PDF, Excel or CSV statement.")
    return "txt" if suffix == ".txt" else "csv"


def cell_text(value) -> str:
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, int) or (isinstance(value, float) and value.is_integer() and abs(value) < 1e15):
        number = int(value)
        # With commas a big balance still looks like money; a 12-digit reference stays a plain number.
        return f"{number:,}.00" if 1e7 <= abs(number) < bp.MAX_TXN_AMOUNT else str(number)
    if isinstance(value, float):
        return f"{value:,.2f}"
    return str(value).strip()


def _tidy(rows) -> list[list[str]]:
    out = []
    for row in rows:
        cells = [cell_text(c)[:400] for c in list(row)[:MAX_COLUMNS]]
        if any(cells):
            out.append(cells)
        if len(out) >= MAX_ROWS:
            break
    return out


def xlsx_grids(data: bytes) -> list[list[list[str]]]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = archive.infolist()
            if len(names) > 3000 or sum(n.file_size for n in names) > MAX_UNZIPPED:
                raise CantRead("That Excel file is too big. Export one statement period at a time.")
        import openpyxl
        book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except CantRead:
        raise
    except Exception:
        raise CantRead("That Excel file seems damaged. Download it from your bank again.") from None
    grids = []
    for sheet in book.worksheets[:10]:
        sheet.reset_dimensions()  # some banks write a wrong size into the file
        grids.append(_tidy(sheet.iter_rows(values_only=True)))
    book.close()
    return grids


def xls_grids(data: bytes) -> list[list[list[str]]]:
    if "EncryptedPackage".encode("utf-16-le") in data:
        raise CantRead("This Excel file has a password. Open it, save a copy without the password, and add that copy.")
    import xlrd
    try:
        book = xlrd.open_workbook(file_contents=data, on_demand=True, logfile=io.StringIO())
        grids = []
        for index in range(min(book.nsheets, 10)):
            sheet = book.sheet_by_index(index)
            rows = []
            for r in range(min(sheet.nrows, MAX_ROWS)):
                row = []
                for cell in sheet.row(r)[:MAX_COLUMNS]:
                    if cell.ctype == xlrd.XL_CELL_DATE:
                        try:
                            row.append(xlrd.xldate_as_datetime(cell.value, book.datemode))
                        except Exception:
                            row.append(cell.value)
                    elif cell.ctype in (xlrd.XL_CELL_ERROR, xlrd.XL_CELL_BOOLEAN):
                        row.append("")
                    else:
                        row.append(cell.value)
                rows.append(row)
            grids.append(_tidy(rows))
        return grids
    except xlrd.XLRDError as exc:
        if "encrypt" in str(exc).lower():
            raise CantRead("This Excel file has a password. Open it, save a copy without the password, and add that copy.") from None
        raise CantRead("That Excel file seems damaged. Download it from your bank again.") from None


class _TableReader(HTMLParser):
    """Rows of every <table> (and of the old Excel XML: <Row><Cell><Data>)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows: list[list[str]] = []
        self.row: list[str] | None = None
        self.cell: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if tag in ("tr", "row"):
            self._end_row()
            self.row = []
        elif tag in ("td", "th", "cell") and self.row is not None:
            self._end_cell()
            self.cell = []
        elif tag == "br" and self.cell is not None:
            self.cell.append(" ")

    def handle_endtag(self, tag):
        if tag in ("td", "th", "cell"):
            self._end_cell()
        elif tag in ("tr", "row", "table"):
            self._end_row()

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def _end_cell(self):
        if self.cell is not None and self.row is not None:
            self.row.append(re.sub(r"\s+", " ", "".join(self.cell)).strip())
        self.cell = None

    def _end_row(self):
        self._end_cell()
        if self.row and len(self.rows) < MAX_ROWS:
            self.rows.append(self.row)
        self.row = None


def decode(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def html_grid(text: str) -> list[list[str]]:
    reader = _TableReader()
    reader.feed(text)
    reader.close()
    reader._end_row()
    return _tidy(reader.rows)


def delimited_grid(text: str) -> list[list[str]] | None:
    """Rows of a CSV/TSV export, whatever separates the columns and however much stands above them."""
    unnamed = None
    for mark in (",", "\t", ";", "|", "~"):
        if mark not in text:
            continue
        try:
            rows = _tidy(csv.reader(io.StringIO(text), delimiter=mark, skipinitialspace=True))
        except csv.Error:
            continue
        at = bp._find_header_row(rows, HEADER_LIMIT)
        if at == -1:
            if unnamed is None and len(_data_rows(rows)) >= 2:
                unnamed = rows  # real columns, headings Finace doesn't know
            continue
        # An unquoted comma inside the details makes a row too long: put the details back together.
        width, desc = len(rows[at]), bp.columns_for(rows[at])["desc"]
        for i in range(at + 1, len(rows)):
            extra = len([c for c in rows[i]]) - width
            if extra > 0 and desc != -1 and any(rows[i][width:]):
                rows[i] = rows[i][:desc] + [" ".join(rows[i][desc:desc + extra + 1])] + rows[i][desc + extra + 1:]
        return rows
    return unnamed


# ── PDF words → grid ────────────────────────────────────────────────────────
MONEY_HEADS = re.compile(r"withdrawal|debit|deposit|credit|amount|balance|\bdr\b|\bcr\b")
STOP_LINE = re.compile(r"^(?:opening|closing|total|sub ?total|grand total|transaction total|balance [bc]/?f|brought forward|carr(?:y|ied) forward|"
                       r"page\b|statement\b|generated|this is|registered|note\b|\*{2,}|-{3,}|legend|disclaimer|end of)", re.I)
PDF_MONEY = re.compile(r"^[-+−(]?(?:₹|rs\.?|inr)?[-+−]?(?:\d{1,3}(?:,\d{2,3})*|\d{1,9})\.\d{2}\)?(?:\(?(?:cr|dr)\)?\.?)?$", re.I)
MARK = re.compile(r"^\(?(?:cr|dr)\)?\.?$", re.I)


def lines_of(words: list[dict]) -> list[list[dict]]:
    lines: list[list[dict]] = []
    for word in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if lines and abs(word["top"] - lines[-1][0]["top"]) <= 3:
            lines[-1].append(word)
        else:
            lines.append([word])
    return [sorted(line, key=lambda w: w["x0"]) for line in lines]


def _text(line: list[dict]) -> str:
    return " ".join(w["text"] for w in line)


def _clusters(line: list[dict]) -> list[dict]:
    """Words that stand together: the headings "Withdrawal Amt." and "Closing Balance" are one each."""
    out: list[dict] = []
    for w in line:
        height = max(w["bottom"] - w["top"], 5)
        if out and w["x0"] - out[-1]["x1"] < height * 0.75:
            out[-1]["x1"] = max(out[-1]["x1"], w["x1"])
            out[-1]["text"] += " " + w["text"]
        else:
            out.append({"x0": w["x0"], "x1": w["x1"], "text": w["text"]})
    return out


def heading_in(lines: list[list[dict]]) -> tuple[int, list[dict]] | None:
    """(index of the line after the heading, its columns), or None."""
    for i, line in enumerate(lines):
        low = _text(line).lower()
        if "date" not in low or len(MONEY_HEADS.findall(low)) < 2 or bp.DATE_PAT.search(low):
            continue
        heads = _clusters(line)
        if len(heads) < 3:
            continue
        end = i + 1
        height = max(line[0]["bottom"] - line[0]["top"], 5)
        while end < len(lines) and end <= i + 2 and lines[end][0]["top"] - lines[end - 1][0]["top"] < height * 1.9:
            below = _clusters(lines[end])
            if bp.DATE_PAT.search(_text(lines[end])) or any(PDF_MONEY.match(w["text"]) for w in lines[end]):
                break
            homes = [next((h for h in heads if b["x0"] < h["x1"] + 2 and b["x1"] > h["x0"] - 2), None) for b in below]
            if any(h is None for h in homes):
                break
            for b, h in zip(below, homes):
                h["text"] += " " + b["text"]
                h["x0"], h["x1"] = min(h["x0"], b["x0"]), max(h["x1"], b["x1"])
            end += 1
        cols = bp.columns_for([h["text"] for h in heads])
        if cols["date"] != -1 and (cols["debit"] != -1 or cols["credit"] != -1 or cols["amount"] != -1):
            return end, heads
    return None


class WordGrid:
    """Collects the rows of all pages; a page without its own heading uses the one before."""

    def __init__(self):
        self.heads: list[dict] = []
        self.header: list[str] = []
        self.rows: list[list[str]] = []

    def add_page(self, words: list[dict]) -> None:
        lines = lines_of(words)
        found = heading_in(lines)
        if found:
            start, heads = found
            if not self.header:
                self.header = [h["text"] for h in heads]
            if len(heads) == len(self.header):
                self.heads = heads
        elif self.heads:
            start = 0
        else:
            return
        lines = lines[start:]
        cols = bp.columns_for(self.header)
        dated = [self._read(line, cols) for line in lines]
        tops = [line[0]["top"] for line in lines]
        starts = [i for i, r in enumerate(dated) if r["date"]]
        if not starts:
            return
        # Details printed above the date line (cells centred top to bottom) belong to the nearest date.
        before = [i for i in range(starts[0]) if not STOP_LINE.match(_text(lines[i])) and dated[i]["words"]]
        centred = bool(found) and bool(before) and tops[starts[0]] - tops[before[-1]] < 16
        current = None
        made: dict[int, dict] = {}
        for i in starts:
            made[i] = dated[i]
        for i, row in enumerate(dated):
            if row["date"]:
                current = i
                last_top = tops[i]
                continue
            if STOP_LINE.match(_text(lines[i])):
                current = None
                continue
            home = current
            if centred:
                after = next((s for s in starts if s > i), None)
                if after is not None and (home is None or tops[after] - tops[i] < tops[i] - tops[home]):
                    home = after
                if home is not None and abs(tops[home] - tops[i]) > 40:
                    home = None
            elif home is not None and tops[i] - last_top > 26:
                current = home = None  # a gap: footer text, not details
            if home is None:
                continue
            last_top = tops[i]
            target = made[home]
            if row["money"] and target["money"]:
                # A second payment under the same printed date.
                row["date"] = target["date"]
                made[i] = row
                current = i
                continue
            target["money"].update(row["money"])
            if i < home:
                target["above"] = target.get("above", []) + row["words"]
            else:
                target["words"] += row["words"]
        for i in sorted(made):
            row = made[i]
            if not row["money"]:
                continue
            cells = [""] * len(self.header)
            cells[cols["date"]] = row["date"]
            if cols["desc"] != -1:
                cells[cols["desc"]] = " ".join(row.get("above", []) + row["words"])
            for index, value in row["money"].items():
                cells[index] = value
            if len(self.rows) < MAX_ROWS:
                self.rows.append(cells)

    def _read(self, line: list[dict], cols: dict) -> dict:
        """One printed line: its date, the amounts by column, and the other words."""
        text_end = self.heads[cols["desc"]]["x0"] if cols["desc"] != -1 else self.heads[cols["date"]]["x1"]
        numeric = [i for i in range(len(self.heads)) if i not in (cols["date"], cols["desc"]) and self.heads[i]["x0"] > text_end - 5]
        money: dict[int, tuple[float, str]] = {}
        rest: list[dict] = []
        last_money: int | None = None
        last_x1 = -1e9
        for w in line:
            if last_money is not None and MARK.match(w["text"]) and w["x0"] - last_x1 < 16:
                x, value = money[last_money]
                money[last_money] = (x, f"{value} {w['text'].strip('().')}")
                continue
            if PDF_MONEY.match(w["text"]) and numeric:
                distance, index = min((self._distance(w, self.heads[i]), i) for i in numeric)
                if distance < 45 and (index not in money or w["x0"] > money[index][0]):
                    money[index] = (w["x0"], w["text"])
                    last_money, last_x1 = index, w["x1"]
                    continue
            last_money = None
            rest.append(w)
        joined = _text(rest)
        found = bp.DATE_PAT.search(joined)
        left_edge = self.heads[cols["date"]]["x1"] + 45
        when = ""
        if found and rest:
            position, start = 0, None
            for w in rest:  # the date must stand in (or near) the date column, not inside the details
                if position <= found.start() < position + len(w["text"]) + 1:
                    start = w["x0"]
                    break
                position += len(w["text"]) + 1
            if start is not None and start < left_edge and found.start() <= 12:
                when = found.group(1)
                joined = (joined[:found.start()] if not joined[:found.start()].strip().isdigit() else "") + joined[found.end():]
        words = []
        for token in joined.split():
            # Dates, serial and reference numbers from the side columns say nothing about the payment.
            if bp.DATE_PAT.fullmatch(token) or token in ("-", "₹", "|", "INR") or (token.isdigit() and len(token) >= 9):
                continue
            words.append(token)
        return {"date": when, "money": {i: v for i, (_, v) in money.items()}, "words": words}

    @staticmethod
    def _distance(w: dict, head: dict) -> float:
        return min(abs(w["x1"] - head["x1"]), abs(w["x0"] - head["x0"]), abs((w["x0"] + w["x1"] - head["x0"] - head["x1"]) / 2))

    def grid(self) -> list[list[str]]:
        return [self.header] + self.rows if self.rows else []


def join_tables(tables: list[list[list]]) -> list[list[str]]:
    """Ruled tables of all pages as one; later pages often leave the heading out."""
    out: list[list[str]] = []
    width = 0
    for table in tables:
        rows = [[re.sub(r"\s+", " ", str(c or "")).strip() for c in row] for row in table]
        at = bp._find_header_row(rows)
        if at != -1:
            if not out:
                out.append(rows[at])
                width = len(rows[at])
            rows = rows[at + 1:]
        elif not out:
            continue
        out += [r for r in rows if len(r) == width]
    return out if len(out) > 1 else []


# ── Does it add up? ─────────────────────────────────────────────────────────
def payment_lines(text: str) -> int:
    """How many printed lines look like a payment: an amount and a balance on one line."""
    return sum(1 for line in text.splitlines() if len(line) < 400 and not STOP_LINE.match(line.strip()) and len(bp.money_tokens(line)) >= 2)


def _signed(t: bp.Transaction) -> float:
    return t.credit if t.txn_type == "CREDIT" else -t.debit


def chain(txns: list[bp.Transaction]) -> dict:
    """Follow the running balance. {pairs, bad: [index], newest_first}"""
    def walk(order):
        pairs, bad, last, moved = 0, [], None, 0.0
        for index in order:
            t = txns[index]
            moved += _signed(t)
            if not t.balance:  # not printed on this row: check at the next one that has it
                continue
            if last is not None:
                pairs += 1
                if abs(t.balance - last - moved) > 0.02:
                    bad.append(index)
            last, moved = t.balance, 0.0
        return pairs, bad
    forward = walk(range(len(txns)))
    backward = walk(range(len(txns) - 1, -1, -1))
    best, newest_first = (backward, True) if len(backward[1]) < len(forward[1]) else (forward, False)
    return {"pairs": best[0], "bad": best[1], "newest_first": newest_first}


def printed_totals(text: str) -> dict:
    """What the statement itself says: opening and closing balance, total debits and credits."""
    out: dict = {"totals": []}
    flat = re.sub(r"[ \t]+", " ", text)
    number = r"(-?[\d,]{1,15}\.\d{2})"
    summary = re.search(rf"opening balance dr count cr count debits credits closing bal\w{{0,4}}\s{{1,3}}{number} (\d{{1,5}}) (\d{{1,5}}) {number} {number} {number}", flat, re.I)
    if summary:
        values = [bp.parse_amount(summary.group(i)) for i in (1, 4, 5, 6)]
        return {"opening": values[0], "closing": values[3], "totals": [(values[1], values[2])],
                "counts": (int(summary.group(2)), int(summary.group(3)))}
    for line in flat.splitlines():
        low = line.lower()
        if not ("opening bal" in low or "closing bal" in low or "total" in low[:40]):
            continue
        found = [bp.balance_money(token) for _, token in bp.money_tokens(line)]
        if not found:
            continue
        if "opening bal" in low and "closing bal" not in low:
            out.setdefault("opening", found[-1])
        elif "closing bal" in low and "opening bal" not in low:
            out["closing"] = found[-1]
        elif len(found) >= 2 and re.match(r"^\W{0,3}(?:grand |sub |transaction )?total", low):
            out["totals"].append((abs(found[0]), abs(found[1])))
    return out


def trust_report(txns: list[bp.Transaction], text: str = "") -> dict:
    """{status: matched | check | unknown, message, rows, doubtful: [{index, reason}]}"""
    n = len(txns)
    rows = f"{n} row{'' if n == 1 else 's'} read"
    result = chain(txns)
    printed = printed_totals(text)
    out_sum = round(sum(t.debit for t in txns if t.txn_type != "CREDIT"), 2)
    in_sum = round(sum(t.credit for t in txns if t.txn_type == "CREDIT"), 2)
    doubtful = []

    def done(status, message):
        return {"status": status, "message": message, "rows": n, "doubtful": doubtful[:MAX_DOUBTFUL]}

    expected = payment_lines(text)
    if n < expected * 0.9 and expected - n >= 2:
        for index in result["bad"]:
            doubtful.append({"index": index, "reason": "A row may be missing before this one."})
        return done("check", f"{rows}, but this statement seems to have about {expected}. Please compare the rows.")
    if result["pairs"]:
        for index in result["bad"]:
            doubtful.append({"index": index, "reason": "This amount doesn't fit the balances around it. A row may be missing here, or the amount was misread."})
        if doubtful:
            k = len(doubtful)
            return done("check", f"{rows}. {k} {'does' if k == 1 else 'do'} not fit your bank's running balance. Please check {'it' if k == 1 else 'them'}.")
        # The middle fits. Do the two ends?
        order = list(reversed(txns)) if result["newest_first"] else txns
        first, last = next(t for t in order if t.balance), next(t for t in reversed(order) if t.balance)
        started = round(first.balance - _signed(first), 2) if first is order[0] else None
        if printed.get("counts") and sum(printed["counts"]) != n:
            return done("check", f"{rows}, but your bank counts {sum(printed['counts'])}. Compare the first and the last day.")
        if started is not None and printed.get("opening") and abs(started - printed["opening"]) > 0.02:
            return done("check", f"{rows}. The opening balance doesn't fit, so a payment may be missing at the start.")
        if printed.get("closing") and last is order[-1] and abs(last.balance - printed["closing"]) > 0.02:
            return done("check", f"{rows}. The closing balance doesn't fit, so a payment may be missing at the end.")
        return done("matched", f"{rows}. Every balance matches your bank.")
    if printed["totals"]:
        if any(abs(a - out_sum) < 0.02 and abs(b - in_sum) < 0.02 or abs(a - in_sum) < 0.02 and abs(b - out_sum) < 0.02 for a, b in printed["totals"]):
            return done("matched", f"{rows}. The totals match your bank.")
        if len(printed["totals"]) == 1:
            return done("check", f"{rows}, but the totals printed by your bank are different. Please compare the rows.")
    return done("unknown", f"{rows}. This file shows no running balance, so Finace can't check the total.")


# ── Columns a person can correct ────────────────────────────────────────────
def signature(header: list[str]) -> str:
    """The same for every statement with this heading, so a correction is used again next month."""
    plain = "|".join(re.sub(r"[^a-z]+", "", str(h).lower()) for h in header)
    return hashlib.sha256(f"{len(header)}:{plain}".encode()).hexdigest()[:40]


def clean_columns(raw, width: int) -> dict | None:
    """The person's choice, checked: {date, desc, debit, credit, amount, drcr, balance} → column number."""
    if not isinstance(raw, dict):
        return None
    out = {}
    for key in bp.COLUMN_KEYS:
        value = raw.get(key, -1)
        out[key] = value if isinstance(value, int) and not isinstance(value, bool) and -1 <= value < width else -1
    money = [out[k] for k in ("debit", "credit", "amount") if out[k] != -1]
    return out if out["date"] != -1 and money else None


def _data_rows(grid: list[list[str]]) -> list[list[str]]:
    return [r for r in grid if len(r) >= 3 and any(bp.DATE_PAT.search(c) for c in r[:4]) and any(bp.is_money(c) for c in r)]


def _split_heading(grid: list[list[str]]) -> tuple[list[str], list[list[str]], bool]:
    """(heading, rows, do the headings say what the columns are?)"""
    at = bp._find_header_row(grid, HEADER_LIMIT)
    if at != -1:
        return grid[at], grid[at + 1:], True
    rows = _data_rows(grid)
    width = max((len(r) for r in rows), default=0)
    names = [f"Column {i + 1}" for i in range(width)]
    if rows:
        above = grid[:grid.index(rows[0])]
        if above and len(above[-1]) == width and sum(bool(c) for c in above[-1]) >= width - 1 and not any(bp.is_money(c) for c in above[-1]):
            names = above[-1]
    return names, [r + [""] * (width - len(r)) for r in rows], False


def guess_columns(rows: list[list[str]]) -> dict | None:
    """Work out unknown columns from the numbers: only the right choice makes every balance fit."""
    sample = rows[:60]
    if len(sample) < 3:
        return None
    width = len(sample[0])
    filled = [[r[i] for r in sample if r[i] not in ("", "-")] for i in range(width)]
    dates = [i for i in range(width) if filled[i] and sum(bool(bp.DATE_PAT.search(c)) for c in filled[i]) > len(sample) * 0.8]
    numbers = [i for i in range(width) if filled[i] and i not in dates and sum(bp.is_money(c) for c in filled[i]) >= len(filled[i]) * 0.9][:6]
    words = [i for i in range(width) if i not in dates and i not in numbers and filled[i]]
    if not dates or not numbers or not words:
        return None
    base = {**dict.fromkeys(bp.COLUMN_KEYS, -1), "date": dates[0], "desc": max(words, key=lambda i: sum(len(c) for c in filled[i]))}
    choices = [{**base, "debit": a, "credit": b, "balance": c} for a in numbers for b in numbers for c in numbers if len({a, b, c}) == 3]
    for choice in choices:
        result = chain(bp.parse_table(sample, "", columns=choice))
        if result["pairs"] >= max(2, len(sample) - 2) and not result["bad"]:
            return choice
    for amount in numbers:  # one amount column without signs: the balance gives the direction
        for balance in numbers:
            if amount != balance:
                choice = {**base, "amount": amount, "balance": balance}
                result = chain(bp.reconcile_with_balance(bp.parse_table(sample, "", columns=choice)))
                if result["pairs"] >= max(2, len(sample) - 2) and len(result["bad"]) == 0:
                    return choice
    return None


class _Reading:
    def __init__(self, txns, grid=None, columns=None, remembered=False, sure_heading=True, expected=0):
        self.txns, self.grid, self.columns, self.remembered, self.sure_heading = txns, grid, columns, remembered, sure_heading
        result = chain(txns)
        self.good = result["pairs"] - len(result["bad"])
        self.perfect = len(txns) >= max(3, expected * 0.95) and result["pairs"] >= 2 and not result["bad"]

    @property
    def score(self):
        return (self.good, len(self.txns))


def from_grid(grid: list[list[str]], bank: str, columns=None, layouts: dict | None = None, expected: int = 0) -> _Reading | None:
    """Transactions from a grid, with the person's columns when there are any."""
    if not grid:
        return None
    header, rows, sure = _split_heading(grid)
    if not rows:
        return None
    key = signature(header)
    chosen, remembered = None, False
    if columns and columns.get("signature") in (None, "", key):
        chosen = clean_columns(columns, len(header))
    if chosen is None and layouts and key in layouts:
        chosen = clean_columns(layouts[key], len(header))
        remembered = chosen is not None
    if not sure and chosen is None:
        chosen = guess_columns(rows)
    if not sure and chosen is None:
        return _Reading([], [header] + rows, dict.fromkeys(bp.COLUMN_KEYS, -1), sure_heading=False)
    table = [header] + rows
    txns = bp.parse_table(table, bank, columns=chosen) if sure else bp.parse_table(rows, bank, columns=chosen)
    used = chosen or bp.columns_for(header)
    one_column = used["debit"] == -1 and used["credit"] == -1
    if chosen is None or one_column:
        txns = bp.reconcile_with_balance(txns)
    return _Reading(txns, table, used, remembered, sure, expected)


def _layout(reading: _Reading) -> dict | None:
    if not reading.grid:
        return None
    header, rows = reading.grid[0], reading.grid[1:]
    sample = [[c[:60] for c in r] for r in rows if any(bp.DATE_PAT.search(c) for c in r)][:5]
    return {"signature": signature(header), "header": [h[:60] for h in header], "rows": sample, "columns": reading.columns, "remembered": reading.remembered}


def _result(reading: _Reading, *, bank: str, kind: str, text: str, pages: int) -> dict:
    txns = bp.clean_rows(reading.txns)
    out = []
    for t in txns:
        credit = t.txn_type == "CREDIT"
        amount = round(t.credit if credit else t.debit, 2)
        out.append({"date": t.date, "desc": t.description, "amount": amount if credit else -amount, "raw_amount": amount,
                    "type": "Credit" if credit else "Debit", "cat": t.category, "page": 1})
    return {"transactions": out, "transaction_count": len(out), "pages_processed": pages,
            "total_income": round(sum(r["raw_amount"] for r in out if r["amount"] > 0), 2),
            "total_expense": round(sum(r["raw_amount"] for r in out if r["amount"] < 0), 2),
            "bank": "" if bank == "Unknown Bank" else bank, "kind": kind,
            "trust": trust_report(txns, text) if out else None, "layout": _layout(reading)}


# ── Reading one file ────────────────────────────────────────────────────────
OWN_READERS = ("Paytm", "Slice", "IDFC First", "Indian Bank", "Indian Overseas")


def _read_pdf(data: bytes, filename: str, columns, layouts, progress: Progress) -> dict:
    import pdfplumber
    with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
        tmp.write(data)
        path = tmp.name
    try:
        texts, words_grid = [], WordGrid()
        with pdfplumber.open(path) as pdf:
            pages = len(pdf.pages)
            if pages > MAX_PAGES:
                raise CantRead(f"That PDF has {pages} pages. Finace reads up to {MAX_PAGES}: download a shorter period.")
            for number, page in enumerate(pdf.pages, 1):
                texts.append(page.extract_text() or "")
                try:
                    words_grid.add_page(page.extract_words(x_tolerance=2))
                except Exception:
                    logger.info("Word places unusable on page %s.", number, exc_info=True)
                page.close()
                progress(number, pages)
        text = "\n".join(texts)
        if len(text.strip()) < 100:
            text = bp.ocr_pdf(path) if pages <= 30 else ""
        bank = bp.detect_bank(text, Path(filename or "").stem)
        expected = payment_lines(text)
        by_place = from_grid(words_grid.grid(), bank, columns, layouts, expected)
        if columns and by_place and by_place.txns:
            return _result(by_place, bank=bank, kind="pdf", text=text, pages=pages)

        def own():
            return _Reading(bp.parse_pdf(path, full_text=text), expected=expected) if any(name in bank for name in OWN_READERS) else None

        def ruled():
            with pdfplumber.open(path) as pdf:
                tables = []
                for page in pdf.pages:
                    tables += page.extract_tables() or []
                    page.close()
            return from_grid(join_tables(tables), bank, columns, layouts, expected)

        best = None
        for way in (own, lambda: by_place, ruled, lambda: _Reading(bp.parse_text_lines(text), expected=expected)):
            try:
                reading = way()
            except Exception:
                logger.info("One way of reading this PDF failed.", exc_info=True)
                continue
            if reading is None:
                continue
            if best is None or reading.score > best.score:
                best = reading
            if best.perfect:
                break
        best = best or _Reading([])
        if not best.grid and by_place and by_place.grid:
            # Nothing to correct in plain lines; offer the columns seen on the page.
            best.grid, best.columns = by_place.grid, by_place.columns
        return _result(best, bank=bank, kind="pdf", text=text, pages=pages)
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def read(data: bytes, filename: str, *, password: str = "", columns: dict | None = None, layouts: dict | None = None,
         progress: Progress = lambda done, total: None) -> dict:
    """Read a statement file. Raises CantRead or bank_parser.PdfLocked with a reason for the person."""
    if len(data) > MAX_BYTES:
        raise CantRead("Statements can be up to 10 MB.")
    kind = kind_of(data, filename)
    if kind == "pdf":
        return _read_pdf(bp.unlock_pdf(data, password), filename, columns, layouts, progress)
    if kind in ("xlsx", "xls"):
        grids = xlsx_grids(data) if kind == "xlsx" else xls_grids(data)
        text = ""
    else:
        text = decode(data)
        if len(text) > 4_000_000:
            raise CantRead("That file is too long. Export one statement period at a time.")
        grids = [html_grid(text)] if kind == "html" else [delimited_grid(text) or []]
    progress(1, 2)
    best, best_text = None, text
    for grid in grids:
        if not grid:
            continue
        sheet_text = "\n".join("  ".join(c for c in row if c) for row in grid)
        reading = from_grid(grid, bp.detect_bank(sheet_text, Path(filename or "").stem), columns, layouts)
        if reading and (best is None or reading.score > best.score):
            best, best_text = reading, sheet_text
    if best is None and kind in ("csv", "txt"):
        lines = _Reading(bp.parse_text_lines(text))  # pasted or spaced-out text without real columns
        if lines.txns:
            best, best_text = lines, text
    progress(2, 2)
    return _result(best or _Reading([]), bank=bp.detect_bank(best_text, Path(filename or "").stem), kind="xls" if kind == "html" else kind,
                   text=best_text, pages=1)
