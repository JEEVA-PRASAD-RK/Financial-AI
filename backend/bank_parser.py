"""
bank_statement_parser.py  v3.1
================================
Universal Indian Bank Statement Parser
Fixed v3.1:
  - parse_table() fallback order: Kotak (>=7 cols) now checked BEFORE Indian Bank (>=5 cols)
  - Removed duplicate parse_iob_pdf definition (kept only the correct "FIXED" version)
  - IOB header detection now also handles pages without a header row
  - Kotak: description '\n' collapsing, ATL/CHRG transactions correctly categorised
  - Improved detect_bank: added KKBK IFSC code match for Kotak

Supports: SBI, Canara Bank (OCR), Kotak Mahindra, IDFC First,
          Indian Overseas Bank (IOB), Indian Bank, Slice, Paytm
"""

import csv
import io
import re
import sys
import argparse
import json
from datetime import date
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import Optional
import pdfplumber
import pandas as pd

# ─────────────────────────── DATA MODEL ──────────────────────────────────────

@dataclass
class Transaction:
    date: str = ""
    description: str = ""
    debit: float = 0.0
    credit: float = 0.0
    balance: float = 0.0
    txn_type: str = ""
    category: str = ""
    bank: str = ""
    account_holder: str = ""
    source_file: str = ""

# ─────────────────────────── CATEGORISATION ──────────────────────────────────

# (category, distinctive names, whole words). A distinctive name counts anywhere,
# even glued to other text ("SWIGGYLTD", "IRCTCAPP"). A whole word must stand
# alone: "ctc" must not match IRCTC, nor "emi" PREMIUM, nor "tea" TEAM. The first
# rule that fits wins, so the more specific ones come first.
_RULES = [
    ("Salary / Income", r"payroll|stipend|fellowship|eternal\s*limited", r"salary|salaries|sal\s*cr(?:edit)?|ctc|wages?|hike|increment"),
    ("Insurance", r"insurance|irdai|policybazaar|acko|star\s*health|hdfc\s*life|icici\s*pru|sbi\s*life|max\s*life", r"lic|policy|premium"),
    ("Investment", r"mutual\s*fund|zerodha|groww|upstox|angel\s*one|kuvera|smallcase|coinswitch|coindcx|demat|fixed\s*deposit|recurring\s*deposit|indian\s*clearing\s*corp",
     r"sip|invest(?:ment|ments|ing)?|nse|bse|shares?|stocks?|fd|rd\s*(?:a/?c|instal\w*)|ppf|nps"),
    ("Entertainment", r"netflix|spotify|hotstar|youtube|sonyliv|bookmyshow|apple\s*media|prime\s*video|amazon\s*prime|cinepolis",
     r"prime|zee5|movies?|cinemas?|pvr|inox|games?|gaming|steam|concert|theatre|theater|multiplex"),
    ("Food & Dining", r"zomato|swiggy|starbucks|mcdonald|dominos|domino|burger\s*king|restaurant|biryani|bakery|chai\s*point|chaayos|barista|cafe\s*coffee|haldiram|"
                      r"saravana\s*bhavan|tea\s*lion|ambi\s*hotel|karupatti|avenue\s*food|street\s*of\s*arabia|pizza\s*hut|udankudi|saheera|eatclub|eatfit|behrouz|faasos",
     r"foods?|cafe|coffees?|hotel|kfc|pizzas?|dine|dining|eat|eats|mess|canteen|tiffins?|tea|teas|chai|chais|juice|snacks?|lunch|dinner|breakfast|mangos?|idli|dosa|bhavan|sweets?|ice\s*creams?"),
    ("Shopping", r"blinkit|grofers|zepto|bigbasket|big\s*basket|jiomart|dunzo|instamart|dmart|avenue\s*supermart|flipkart|myntra|meesho|nykaa|decathlon|tanishq|taneira|"
                 r"croma|reliance\s*(?:retail|digital|trends|fresh|smart)|westside|pantaloons|lifestyle\s*int|shoppers\s*stop|big\s*bazaar|cotton\s*house|ikea|lenskart|"
                 r"firstcry|ekart|supermarket|hypermarket|grocer|unipinindia|ecom.uni",
     r"amazon|ajio|h\s*&\s*m|zara|zudio|max\s*fashion|stores?|mart|mall|shopping|clothes|shoes|shirts?|vegetables?|milk|kirana|rice|atta|dal|fruits?|groceries"),
    ("Fuel & Energy", r"indian\s*oil|bharat\s*petro|hindustan\s*petro|petrol|bheru\s*elec", r"fuel|diesel|bpcl|hpcl|iocl|cng|petroleum|ev\s*charging"),
    ("Transport", r"irctc|indian\s*railway|railway|rapido|redbus|abhibus|makemytrip|goibibo|cleartrip|ixigo|indigo\s*air|interglobe|air\s*india|airline|fastag|namma\s*yatri|paytm\s*travel|blusmart",
     r"ola|olacabs|uber|metro|bmtc|mtc|ksrtc|tnstc|bus|buses|trains?|flights?|cabs?|auto|taxi|toll|parking"),
    ("Healthcare", r"pharmeasy|netmeds|medplus|pharmacy|pharma\b|hospital|clinic|diagnostic|practo|cult\.?fit|thyrocare",
     r"apollo|1mg|doctor|dr\.\s*\w+|labs?|medicines?|medicals?|health|healthcare|dental|dentist|gym"),
    ("Rent & Utilities", r"electricity|bescom|tangedco|tneb|mahadiscom|msedcl|adani\s*elec|tata\s*power|torrent\s*power|bses|water\s*bill|gas\s*bill|indane|hp\s*gas|bharat\s*gas|"
                         r"mahanagar\s*gas|landlord|house\s*owner|sms.chg|amc.chg|atm.amc|nobroker",
     r"rent|rental|maintenance|society|flat|lpg|bwssb"),
    ("Mobile & Internet", r"airtel|bsnl|vodafone|tata\s*sky|tata\s*play|recharge|mobile\s*bill|broadband|act\s*fibernet|google\s*india\s*digital|google\s*cloud",
     r"jio|jiofiber|vi|dth|internet(?!\s*banking)|wifi|postpaid|prepaid"),
    ("Loan / EMI", r"lendingkart|mpokket|krazybee|northarc|northern\s*arc|navi\s*lim|l.?t\s*fin|bajaj\s*fin|kreditbee|moneyview|samukh|mobiler",
     r"emis?|loans?|finance|finserv|nach|ecs|l\s*and\s*t|slice"),
    ("Education", r"school|college|university|tuition|exam\s*fee|jeppiaar|library|exam\s*cell|udemy|coursera|byju|unacademy", r"courses?|fees"),
    ("Cash / ATM", r"atm.wdl|atm.wd|atm\s*withdrawal|atl/|atm.nfs|atm.cash|cash\s*withdrawal|cash\s*deposit|tran\s*date.*atm|bna.*chennai|bnasemmancherry|chrg.atm|chrg.pos", r"cdm|atm"),
    ("Interest Income", r"interest\s*cr|interest\s*credit|savings\s*interest|monthly\s*savings|int\.pd|credit\s*interest", r""),
    ("Income / Receipts", r"npci\s*cr|post\s*matri|festival\s*allow", r"dividends?"),
    ("Refund / Cashback", r"cashback|cash\s*back", r"refund(?:ed)?|rewards?|bonus|rebate"),
    ("Bank Transfer", r"fund\s*transfer|self\s*transfer|bank\s*transfer", r"neft|rtgs|imps|ift"),
    ("Tax / Government", r"income\s*tax|it\s*dept|government|passport\s*seva", r"tax|gst|tds|govt|challan"),
    ("UPI Payment", r"google\s*pay|phonepe", r"gpay|paytm|bhim|upi"),
]
# Letters on either side break a whole word; digits, "/", "_" and "@" don't.
CATEGORY_RULES = [
    (re.compile("|".join(p for p in (names, rf"(?<![a-z])(?:{words})(?![a-z])" if words else "") if p)), category)
    for category, names, words in _RULES
]


def categorise(text: str) -> str:
    t = text.lower()
    for pattern, category in CATEGORY_RULES:
        if pattern.search(t):
            return category
    return "Others"

# ─────────────────────────── AMOUNT HELPERS ──────────────────────────────────

def parse_amount(text) -> float:
    if not text or str(text).strip() in ("-", "", "Nil", "nil", "N/A", "None", "nan"):
        return 0.0
    cleaned = re.sub(r"[₹,\s]", "", str(text)).replace("−", "-")
    cleaned = re.sub(r"(?i)\(?(cr|dr)\)?\.?\s*$", "", cleaned).strip()
    cleaned = re.sub(r"^INR\s*", "", cleaned, flags=re.IGNORECASE)
    try:
        return abs(float(cleaned))
    except ValueError:
        return 0.0

# A cell or token only counts as money when it is shaped like money:
#   1,23,456.78 | 123,456.78 | 650.00 | 650 | ₹650 | 650.00 Cr | -650.00
# Account numbers, cheque/UPI references, dates and years are not.
MONEY_RE = re.compile(
    r"^(?:INR|Rs\.?|₹)?\s*[-+]?\s*(?:\d{1,3}(?:,\d{2})*,\d{3}|\d{1,3}(?:,\d{3})+|\d{1,7})(?:\.\d{1,2})?\s*\(?(?:cr|dr)?\)?\.?$",
    re.I,
)
MAX_TXN_AMOUNT = 100_000_000  # ₹10 crore: anything bigger in one row is a misread


def is_money(text) -> bool:
    raw = str(text or "").strip()
    if not raw or DATE_PAT.fullmatch(raw) or re.fullmatch(r"\d{1,2}[./]\d{1,2}[./]\d{2,4}", raw):
        return False
    if not MONEY_RE.match(raw):
        return False
    digits = re.sub(r"\D", "", raw.split(".")[0])
    # A bare 4-digit number between 1900 and 2100 with no decimals is a year.
    if re.fullmatch(r"(19|20)\d{2}", raw):
        return False
    return 0 < len(digits) and parse_amount(raw) < MAX_TXN_AMOUNT


def money(text) -> float:
    """parse_amount, but 0 for anything that is not shaped like money."""
    return parse_amount(text) if is_money(text) else 0.0


def balance_money(text) -> float:
    """A balance with its sign: "-500.00" and "500.00 Dr" are money owed to the bank."""
    value = money(text)
    raw = str(text or "").strip().lower().rstrip(".)")
    return -value if raw.endswith("dr") or raw.startswith(("-", "−")) else value


def detect_type(row_text: str, debit: float, credit: float) -> str:
    if credit > 0 and debit == 0:
        return "CREDIT"
    if debit > 0 and credit == 0:
        return "DEBIT"
    u = row_text.upper()
    if re.search(r"UPI/CR\b|DEP\s*TFR|SALARY|NEFT.*CR|IMPS.*CR|IFT.*CR|INTEREST\s*CR|NPCI\s*CR|\bCR\b|\bCREDIT\b|DEPOSIT|RECEIVED", u):
        return "CREDIT"
    if re.search(r"UPI/DR\b|WDL\s*TFR|NACH|ECS|ATM|ATL/|\bDR\b|\bDEBIT\b|WITHDRAW|PAYMENT\b", u):
        return "DEBIT"
    return "UNKNOWN"

# ─────────────────────────── DATE NORMALISER ─────────────────────────────────

DATE_PAT = re.compile(
    r"\b(\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4}"
    r"|\d{1,2}\s+[A-Za-z]{3}\s+\d{2,4}"
    r"|\d{1,2}\s+[A-Za-z]{3}\s+'?\d{2}"
    r"|\d{1,2}[-/][A-Za-z]{3}[-/]\d{2,4}"
    r"|\d{1,2}\.\d{1,2}\.\d{4}"
    r"|\d{4}-\d{2}-\d{2})\b"
)
MONS = dict(jan="01",feb="02",mar="03",apr="04",may="05",jun="06",
            jul="07",aug="08",sep="09",oct="10",nov="11",dec="12")

def norm_date(raw: str) -> str:
    raw = raw.strip().split("\n")[0]
    for pat, fmt in [
        (r"(\d{1,2})\s+([A-Za-z]{3})\s+'(\d{2})", "apos"),
        (r"(\d{1,2})\s+([A-Za-z]{3})\s+(\d{2,4})", "mon"),
        (r"(\d{1,2})[-/]([A-Za-z]{3})[-/](\d{2,4})", "mon"),
        (r"(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})", "dmy"),
        (r"(\d{4})-(\d{2})-(\d{2})", "iso"),
    ]:
        m = re.match(pat, raw)
        if not m:
            continue
        a, b, c = m.groups()
        if fmt == "apos":
            return f"20{c}-{MONS.get(b.lower(),'00')}-{a.zfill(2)}"
        if fmt == "mon":
            y = f"20{c}" if len(c) == 2 else c
            return f"{y}-{MONS.get(b.lower(),'00')}-{a.zfill(2)}"
        if fmt == "dmy":
            y = f"20{c}" if len(c) == 2 else c
            return f"{y}-{b.zfill(2)}-{a.zfill(2)}"
        if fmt == "iso":
            return f"{a}-{b}-{c}"
    return raw

def _real_date(value: str) -> bool:
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False

AMOUNT_PAT = re.compile(r"[\d,]+\.\d{2}")

# ─────────────────────────── BANK DETECTOR ───────────────────────────────────

# The first four letters of a bank's own IFSC, and the name Finace shows.
IFSC_BANKS = {
    "HDFC": "HDFC Bank", "ICIC": "ICICI Bank", "UTIB": "Axis Bank", "SBIN": "SBI", "KKBK": "Kotak Mahindra Bank", "CNRB": "Canara Bank",
    "IDFB": "IDFC First Bank", "IOBA": "Indian Overseas Bank", "IDIB": "Indian Bank", "BARB": "Bank of Baroda", "PUNB": "Punjab National Bank",
    "UBIN": "Union Bank of India", "BKID": "Bank of India", "CBIN": "Central Bank of India", "INDB": "IndusInd Bank", "YESB": "Yes Bank",
    "FDRL": "Federal Bank", "RATN": "RBL Bank", "SIBL": "South Indian Bank", "KARB": "Karnataka Bank", "KVBL": "Karur Vysya Bank",
    "CIUB": "City Union Bank", "BDBL": "Bandhan Bank", "AUBL": "AU Small Finance Bank", "UCBA": "UCO Bank", "MAHB": "Bank of Maharashtra",
    "TMBL": "Tamilnad Mercantile Bank", "DBSS": "DBS Bank", "SCBL": "Standard Chartered Bank", "HSBC": "HSBC Bank", "NESF": "Slice (Small Finance Bank)",
}
# Longer names first: "Union Bank of India" contains "Bank of India", "South Indian Bank" contains "Indian Bank".
BANK_NAMES = sorted([(name.lower(), name) for name in IFSC_BANKS.values() if name not in ("SBI", "Slice (Small Finance Bank)")]
                    + [("state bank of india", "SBI"), ("idfc first", "IDFC First Bank"), ("kotak mahindra", "Kotak Mahindra Bank"),
                       ("indian overseas", "Indian Overseas Bank"), ("tamilnad mercantile", "Tamilnad Mercantile Bank")],
                    key=lambda pair: -len(pair[0]))
OWN_IFSC = re.compile(r"\bIFSC?\b[^\n]{0,24}?(?<![A-Z0-9])([A-Z]{4})0[A-Z0-9]{6}\b", re.I)


def heading_of(text: str) -> str:
    """The part above the rows: only there do names and IFSC codes mean the person's own bank."""
    size = 0
    for line in text[:6000].splitlines(True):
        low = line.lower()
        if "date" in low and re.search(r"debit|withdrawal|credit|deposit|narration|particular|amount", low):
            break
        if DATE_PAT.match(line.strip()) and len(money_tokens(line)) >= (1 if size > 300 else 2):
            break
        size += len(line)
    return text[:size]


def own_bank(text: str) -> str:
    """The statement's own bank from its heading, or ""."""
    heading = heading_of(text)
    ifsc = OWN_IFSC.search(heading)
    if ifsc and ifsc.group(1).upper() in IFSC_BANKS:
        return IFSC_BANKS[ifsc.group(1).upper()]
    low = re.sub(r"\s+", " ", heading.lower())
    found = [(low.index(needle), name) for needle, name in BANK_NAMES if needle in low]
    # "Union Bank of India" at 10 also finds "Bank of India" at 16: the earliest is the full name.
    return min(found)[1] if found else ""


def detect_bank(text: str, fname: str) -> str:
    # Only what stands above the rows: the rows name the other side's banks.
    t, f = heading_of(text)[:3000].lower(), fname.lower()
    # Slice rows name the other side's bank ("IDIB000…", "IDFB0…"), so look for Slice itself first.
    if "slice.bank.in" in text.lower() or "slice small finance bank" in text.lower():
        return "Slice (Small Finance Bank)"
    if "paytm" in f:                                       return "Paytm UPI"
    own = own_bank(text)
    if own:
        return own
    if "slice" in f:                                       return "Slice (Small Finance Bank)"
    if "canara" in t or "canara" in f:                     return "Canara Bank"
    # Kotak: check filename OR IFSC code KKBK in text OR 'kotak mahindra'
    if "kotak" in f or "kotak mahindra" in t or "kkbk" in t:  return "Kotak Mahindra Bank"
    # IDFC FIRST must come before Indian Bank
    if "idfc first" in t or "idfb" in t or "idfb0" in t:  return "IDFC First Bank"
    if "indian overseas" in t or "iob" in f:               return "Indian Overseas Bank"
    # Indian Bank BEFORE SBI
    if "indian bank" in t or "idib000" in t or "idib" in f:   return "Indian Bank"
    if "state bank" in t or "sbin" in t:                   return "SBI"
    if "slice" in t:                                       return "Slice (Small Finance Bank)"
    if "paytm" in t:                                       return "Paytm UPI"
    for word, name in (("hdfc", "HDFC Bank"), ("icici", "ICICI Bank"), ("axis", "Axis Bank"), ("sbi", "SBI"), ("bob", "Bank of Baroda"),
                       ("pnb", "Punjab National Bank"), ("indusind", "IndusInd Bank"), ("federal", "Federal Bank")):
        if re.search(rf"(?<![a-z]){word}(?![a-z])", f):
            return name
    return "Unknown Bank"

def extract_holder(text: str) -> str:
    patterns = [
        r"(?:account\s*holder\s*name|customer\s*name)\s*[:\-]?\s*([A-Z][A-Za-z\s\.]{2,35})",
        r"mr\.?\s+([A-Z][A-Za-z\s\.]{2,30})\b",
    ]
    for p in patterns:
        m = re.search(p, text, re.I | re.M)
        if m:
            n = m.group(1).strip()
            if len(n) > 2 and not re.search(r"account|branch|email|phone|statement|details|savings|currency", n, re.I):
                return n[:40]
    return ""

# ─────────────────────────── TABLE PARSER (generic) ──────────────────────────

def _col_index(header: list[str], patterns: list[str]) -> int:
    """Find first column index matching any of the given regex patterns."""
    for i, h in enumerate(header):
        for p in patterns:
            if re.search(p, h, re.I):
                return i
    return -1

def _find_header_row(table: list, limit: int = 6) -> int:
    """Return index of the first row that looks like a transaction table header."""
    for i, row in enumerate(table[:limit]):
        cells = [str(c or "").strip().lower() for c in row]
        joined = " ".join(cells)
        # A sentence ("Statement from date … to …") is one or two long cells, and a row with a date in it is data.
        if sum(bool(c) for c in cells) < 3 or DATE_PAT.search(joined):
            continue
        if re.search(r"\bdate\b", joined) and (
                re.search(r"debit|withdrawal|credit|deposit|\bdr\b|\bcr\b", joined)
                or ("amount" in joined and re.search(r"narrat|particular|descript|remark|detail|balance", joined))):
            return i
    return -1


COLUMN_KEYS = ("date", "desc", "debit", "credit", "amount", "drcr", "balance")


def columns_for(header_row: list) -> dict:
    """{date, desc, debit, credit, amount, drcr, balance} → column number, -1 when there is none."""
    header = [re.sub(r"\s+", " ", str(h or "")).lower().strip() for h in header_row]

    def first(*patterns, skip=r"(?!)"):
        for p in patterns:  # the best name wins, wherever its column stands
            for i, h in enumerate(header):
                if re.search(p, h) and not re.search(skip, h):
                    return i
        return -1
    col = {
        "date": first(r"(?:tran|txn|trn|post)\w*\.? date", r"^date\b", r"\bdate\b"),
        "debit": first(r"debit|withdrawal|dr\.?\b"),
        "credit": first(r"credit|deposit|cr\.?\b"),
        "balance": first(r"balance|bal\b"),
        "desc": first(r"narrat|particular|descript", r"desc|detail|remark", r"transact", skip=r"\bdate\b|amount|\bid\b|type|balance"),
        "amount": first(r"^amount|amount\s*\(|^amt\b|txn\s*amount|transaction\s*amount"),
        "drcr": first(r"^(dr\s*/\s*cr|cr\s*/\s*dr|type|txn\s*type|transaction\s*type|debit\s*/\s*credit)\.?$"),
    }
    if col["debit"] == col["credit"] != -1:
        # One column for both: signed amounts ("Debit/Credit(₹)"), or the words Dr and Cr.
        shared = col["debit"]
        if col["amount"] == -1:
            col["amount"] = shared
        elif col["drcr"] == -1:
            col["drcr"] = shared
        col["debit"] = col["credit"] = -1
    return col


def parse_table(table: list, bank: str, columns: dict | None = None, header_limit: int = 6) -> list[Transaction]:
    """Rows of a table → transactions. `columns` (from the person, or remembered) beats the header."""
    txns = []
    if not table or len(table) < 2:
        return txns

    # ── Find the real header row (may not be row 0 for Kotak which has a merged title row)
    header_idx = _find_header_row(table, header_limit)
    real_header = header_idx != -1
    if header_idx == -1:
        header_idx = 0  # fallback

    header = table[header_idx]
    col = {**dict.fromkeys(COLUMN_KEYS, -1), **columns} if columns else columns_for(header)
    col_date, col_desc, col_debit, col_credit, col_amount, col_drcr, col_balance = (col[k] for k in COLUMN_KEYS)
    header_found = real_header or bool(columns) or (col_date != -1 and col_amount != -1)
    if columns and not real_header:
        header_idx = -1  # every row is data

    # ── FALLBACK column assignment when header detection fails ──
    # Order matters: check wider tables first (Kotak=7 cols) before narrower (Indian Bank=5 cols)
    if col_date == -1:
        if len(header) >= 7:
            # Kotak-style: # | Date | Description | Ref | Withdrawal | Deposit | Balance
            col_date = 1; col_desc = 2; col_debit = 4; col_credit = 5; col_balance = 6
        elif len(header) >= 5:
            # Indian Bank-style: Date | Transaction Details | Debits | Credits | Balance
            col_date = 0; col_desc = 1; col_debit = 2; col_credit = 3; col_balance = 4

    if col_date    == -1: col_date = 0
    if col_desc    == -1 and not columns: col_desc = 2 if len(header) > 2 else 1

    for row in table[header_idx + 1:]:
        if not row or all((not c or str(c).strip() in ("", "None")) for c in row):
            continue

        rc = [re.sub(r"\s+", " ", str(c or "")).strip() for c in row]

        # ── Date ──────────────────────────────────────────────────────────
        raw_date = rc[col_date] if col_date < len(rc) else ""
        raw_date = raw_date.split("\n")[0].strip()

        if not DATE_PAT.search(raw_date):
            dm = DATE_PAT.search(" ".join(rc[:3]))
            if dm:
                raw_date = dm.group(1)
            else:
                continue

        # ── Description ───────────────────────────────────────────────────
        if -1 < col_desc < len(rc):
            desc_raw = rc[col_desc]
        else:
            desc_raw = " ".join(rc[1:3])

        desc_raw = re.sub(r"\(\d{1,2}-[A-Za-z]{3}-\d{4}\)", "", desc_raw)
        desc = re.sub(r"\s+", " ", desc_raw).strip()[:160]

        # ── Amounts ───────────────────────────────────────────────────────
        def ga(c):
            return money(rc[c]) if c != -1 and c < len(rc) else 0.0

        debit   = ga(col_debit) if col_debit != col_credit else 0.0
        credit  = ga(col_credit) if col_debit != col_credit else 0.0
        balance = balance_money(rc[col_balance]) if -1 < col_balance < len(rc) else 0.0

        # One "Amount" column: the sign or a Dr/Cr column says which way.
        if debit == 0 and credit == 0 and col_amount != -1 and col_amount < len(rc):
            amount_text = rc[col_amount]
            value = ga(col_amount)
            marker = (rc[col_drcr] if col_drcr != -1 and col_drcr < len(rc) else "") + " " + amount_text
            if value:
                if re.search(r"\bcr\b|credit|deposit", marker, re.I) or amount_text.strip().startswith("+"):
                    credit = value
                elif re.search(r"\bdr\b|debit|withdraw", marker, re.I) or amount_text.strip().startswith("-"):
                    debit = value
                else:
                    debit = value  # unsigned single amount: settled below by the balance

        # Without a real header the column guess can be wrong; a wrong guess
        # must not turn a row of reference numbers into money.
        if not header_found and debit and credit:
            continue

        row_text = " ".join(rc)
        txn_type = detect_type(row_text, debit, credit)

        if debit == 0 and credit == 0:
            continue

        txns.append(Transaction(
            date=norm_date(raw_date),
            description=desc,
            debit=debit,
            credit=credit,
            balance=balance,
            txn_type=txn_type,
            category=categorise(desc + " " + row_text),
        ))
    return txns

# ─────────────────────────── INDIAN BANK TABLE PARSER ────────────────────────

def parse_indian_bank_pdf_coords(pdf_path: str) -> list[Transaction]:
    """
    Indian Bank PDFs have no table lines — columns are identified by x-coordinate.
    """
    txns = []
    DATE_X_MAX   = 145
    DESC_X_MAX   = 270
    DEBIT_X_MAX  = 380
    CREDIT_X_MAX = 465
    ROW_TOLERANCE = 4

    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            words = page.extract_words(x_tolerance=3, y_tolerance=3)
            if not words:
                continue

            rows: dict[float, list] = {}
            for w in words:
                top = round(w["top"] / ROW_TOLERANCE) * ROW_TOLERANCE
                rows.setdefault(top, []).append(w)

            sorted_tops = sorted(rows.keys())

            header_top = None
            for top in sorted_tops:
                row_text = " ".join(w["text"] for w in rows[top]).lower()
                if "date" in row_text and ("debit" in row_text or "credit" in row_text):
                    header_top = top
                    break

            if header_top is None:
                header_top = -1

            current_date = ""
            current_desc_parts = []
            current_debit = 0.0
            current_credit = 0.0
            current_balance = 0.0

            def flush(cd, cdesc, cdr, ccr, cbal):
                if not cd or (cdr == 0 and ccr == 0):
                    return None
                desc = re.sub(r"\s+", " ", " ".join(cdesc)).strip()[:160]
                if not desc or len(desc) < 2:
                    return None
                txn_type = "CREDIT" if ccr > 0 and cdr == 0 else "DEBIT"
                return Transaction(
                    date=norm_date(cd),
                    description=desc,
                    debit=cdr, credit=ccr, balance=cbal,
                    txn_type=txn_type,
                    category=categorise(desc),
                )

            for top in sorted_tops:
                if header_top != -1 and top <= header_top:
                    continue

                row_words = rows[top]
                date_words  = [w["text"] for w in row_words if w["x0"] <  DATE_X_MAX]
                desc_words  = [w["text"] for w in row_words if DATE_X_MAX  <= w["x0"] < DESC_X_MAX]
                debit_words = [w["text"] for w in row_words if DESC_X_MAX  <= w["x0"] < DEBIT_X_MAX]
                cred_words  = [w["text"] for w in row_words if DEBIT_X_MAX <= w["x0"] < CREDIT_X_MAX]
                bal_words   = [w["text"] for w in row_words if w["x0"] >= CREDIT_X_MAX]

                date_text  = " ".join(date_words).strip()
                desc_text  = " ".join(desc_words).strip()
                debit_text = " ".join(debit_words).replace("INR", "").replace(",", "").strip()
                cred_text  = " ".join(cred_words).replace("INR", "").replace(",", "").strip()
                bal_text   = " ".join(bal_words).replace("INR", "").replace(",", "").strip()

                if re.search(r"^(date|transaction|debit|credit|balance|total|ending|opening|page\s*\d)", date_text, re.I):
                    continue
                if re.search(r"^(total|ending\s*balance|opening\s*balance|indian\s*bank)", " ".join(w["text"] for w in row_words), re.I):
                    t = flush(current_date, current_desc_parts, current_debit, current_credit, current_balance)
                    if t:
                        txns.append(t)
                    current_date = ""; current_desc_parts = []; current_debit = 0.0; current_credit = 0.0; current_balance = 0.0
                    continue

                has_date = bool(DATE_PAT.search(date_text))

                if has_date:
                    t = flush(current_date, current_desc_parts, current_debit, current_credit, current_balance)
                    if t:
                        txns.append(t)
                    current_date = date_text
                    current_desc_parts = [desc_text] if desc_text else []
                    current_debit   = parse_amount(debit_text) if debit_text not in ("-","","None") else 0.0
                    current_credit  = parse_amount(cred_text)  if cred_text  not in ("-","","None") else 0.0
                    current_balance = parse_amount(bal_text)   if bal_text   not in ("-","","None") else 0.0
                else:
                    if current_date and desc_text:
                        current_desc_parts.append(desc_text)

            t = flush(current_date, current_desc_parts, current_debit, current_credit, current_balance)
            if t:
                txns.append(t)

    return txns


def parse_indian_bank_pdf(pdf_path: str) -> list[Transaction]:
    """
    Indian Bank statements: Date | Transaction Details | Debits | Credits | Balance
    """
    txns = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            tables = None
            for settings in [
                {"vertical_strategy": "lines", "horizontal_strategy": "lines"},
                {"vertical_strategy": "lines_strict", "horizontal_strategy": "lines_strict"},
                {"vertical_strategy": "text", "horizontal_strategy": "lines"},
            ]:
                tables = page.extract_tables(settings)
                if tables:
                    break

            for table in (tables or []):
                if not table or len(table) < 2:
                    continue

                header_idx = -1
                for i, row in enumerate(table[:5]):
                    joined = " ".join(str(c or "").lower() for c in row)
                    if re.search(r"\bdate\b", joined) and re.search(r"debit|credit", joined):
                        header_idx = i
                        break

                if header_idx == -1:
                    continue

                header = [re.sub(r"\s+", " ", str(h or "")).lower().strip()
                          for h in table[header_idx]]

                col_date    = _col_index(header, [r"\bdate\b"])
                col_desc    = _col_index(header, [r"transaction\s*detail|narrat|particular|detail|desc"])
                col_debit   = _col_index(header, [r"\bdebit\b|\bwithdrawal\b"])
                col_credit  = _col_index(header, [r"\bcredit\b|\bdeposit\b"])
                col_balance = _col_index(header, [r"\bbalance\b"])

                if col_date == -1:    col_date = 0
                if col_desc == -1:    col_desc = 1
                if col_debit == -1:   col_debit = 2
                if col_credit == -1:  col_credit = 3
                if col_balance == -1: col_balance = 4

                for row in table[header_idx + 1:]:
                    if not row:
                        continue
                    rc = [re.sub(r"\s+", " ", str(c or "")).strip() for c in row]

                    joined = " ".join(rc).lower()
                    if re.search(r"^(total|ending balance|opening balance|brought forward)", joined):
                        continue
                    if all(c in ("", "-", "None") for c in rc):
                        continue

                    raw_date = rc[col_date] if col_date < len(rc) else ""
                    raw_date = re.sub(r"\(.*?\)", "", raw_date).strip()
                    if not DATE_PAT.search(raw_date):
                        dm = DATE_PAT.search(joined)
                        if dm:
                            raw_date = dm.group(1)
                        else:
                            continue

                    desc_raw = rc[col_desc] if col_desc < len(rc) else ""
                    desc_raw = re.sub(r"\(\d{1,2}-[A-Za-z]{3}-\d{4}\)", "", desc_raw)
                    desc_raw = re.sub(r"\s*\bINR\b\s*$", "", desc_raw, flags=re.IGNORECASE)
                    desc_raw = re.sub(r"\s*-\s*$", "", desc_raw)
                    desc = re.sub(r"\s+", " ", desc_raw).strip()[:160]

                    if not desc or desc in ("-", "None"):
                        continue

                    def ga(col):
                        if col == -1 or col >= len(rc):
                            return 0.0
                        v = rc[col]
                        if v.strip() in ("-", "", "None"):
                            return 0.0
                        return parse_amount(v)

                    debit   = ga(col_debit)
                    credit  = ga(col_credit)
                    balance = ga(col_balance)

                    if debit == 0 and credit == 0:
                        continue

                    raw_debit_cell  = rc[col_debit]  if col_debit  < len(rc) else "-"
                    raw_credit_cell = rc[col_credit] if col_credit < len(rc) else "-"
                    is_credit_cell  = raw_debit_cell.strip()  in ("-", "", "None") and credit > 0
                    is_debit_cell   = raw_credit_cell.strip() in ("-", "", "None") and debit  > 0
                    if is_credit_cell:
                        txn_type = "CREDIT"
                    elif is_debit_cell:
                        txn_type = "DEBIT"
                    else:
                        txn_type = detect_type(joined, debit, credit)

                    txns.append(Transaction(
                        date=norm_date(raw_date),
                        description=desc,
                        debit=debit,
                        credit=credit,
                        balance=balance,
                        txn_type=txn_type,
                        category=categorise(desc + " " + joined),
                    ))

    return txns

# ─────────────────────────── TEXT FALLBACK ───────────────────────────────────

# Paise are required, or any number would count, except after a ₹ sign: "₹379" is money.
AMOUNT_TOKEN = re.compile(
    r"(?<![\w/.\-:])[-+−]?₹\s*[-+]?\d[\d,]*(?:\.\d{1,2})?(?:\s*(?:Cr|Dr)\b)?(?![\w/:])"
    r"|(?<![\w/.\-:])[-+]?(?:\d{1,3}(?:,\d{2})*,\d{3}|\d{1,3}(?:,\d{3})+|\d{1,7})\.\d{2}(?:\s*(?:Cr|Dr)\b)?(?![\w/\-:])",
    re.I,
)


def money_tokens(line: str) -> list[tuple[int, str]]:
    """(position, text) of amounts in a line, ignoring dates, times, account
    and reference numbers (they are blanked out first, keeping positions)."""
    masked = line
    for pattern in (DATE_PAT, re.compile(r"\b\d{1,2}[.]\d{1,2}[.]\d{2,4}\b"),
                    re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b"),
                    re.compile(r"[A-Za-z]*\d[\dA-Za-z/\-]{7,}")):
        masked = pattern.sub(lambda m: " " * len(m.group(0)), masked)
    out = []
    for match in AMOUNT_TOKEN.finditer(masked):
        token = match.group(0).strip()
        if parse_amount(token) < MAX_TXN_AMOUNT:
            out.append((match.start(), token))
    return out


def parse_line(line: str) -> Optional[Transaction]:
    m = DATE_PAT.search(line)
    if not m:
        return None
    found = money_tokens(line)
    if not found:
        return None
    amounts = [token for _, token in found]
    floats = [parse_amount(a) for a in amounts]
    u = line.upper()
    has_cr = bool(re.search(r"UPI/CR|DEP\s*TFR|\bCR\b|\bCREDIT\b|DEPOSIT|SALARY|NEFT.*CR|IFT.*CR|INTEREST\s*CR|NPCI\s*CR", u))
    has_dr = bool(re.search(r"UPI/DR|WDL\s*TFR|\bDR\b|\bDEBIT\b|WITHDRAW|NACH|ECS|ATM|ATL/|PAYMENT", u))
    debit = credit = balance = 0.0
    if len(floats) == 1:
        amt = floats[0]
        if has_cr and not has_dr:
            credit = amt
        else:
            debit = amt
    elif len(floats) == 2:
        balance = floats[-1]
        amt = floats[0]
        if has_cr and not has_dr:
            credit = amt
        else:
            debit = amt
    else:
        balance = floats[-1]
        if has_cr and not has_dr:
            credit = floats[0]
        elif has_dr and not has_cr:
            debit = floats[0]
        else:
            debit, credit = floats[0], floats[1]
    fa = found[0][0]
    fe = m.end()
    desc = re.sub(r"\s+", " ", line[fe:fa] if fa > fe else line[fe:]).strip()[:160]
    first = amounts[0].lower()
    if first.endswith("cr") and debit and not credit:
        credit, debit = debit, 0.0
    elif first.endswith("dr") and credit and not debit:
        debit, credit = credit, 0.0
    txn_type = detect_type(line, debit, credit)
    return Transaction(
        date=norm_date(m.group(1)), description=desc,
        debit=debit, credit=credit, balance=balance,
        txn_type=txn_type, category=categorise(desc + " " + line),
    )

SKIP_RE = re.compile(
    r"^(opening balance|closing balance|total debit|total credit|balance b/?f|"
    r"brought forward|carry forward|summary|statement|page\s*\d|nil|n/a|"
    r"date|particulars|narration|description|please|note:|never share|this is|---)", re.I
)

def parse_delimited(text: str) -> list[Transaction]:
    """CSV/TSV exports: read real columns instead of guessing from numbers."""
    sample = "\n".join(text.splitlines()[:20])
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        return []
    rows = [row for row in csv.reader(io.StringIO(text), dialect) if any(cell.strip() for cell in row)]
    if len(rows) < 2 or max(len(r) for r in rows[:10]) < 3:
        return []
    header_idx = _find_header_row(rows)
    if header_idx == -1:
        joined = [" ".join(r).lower() for r in rows[:6]]
        header_idx = next((i for i, j in enumerate(joined) if "date" in j and "amount" in j), -1)
    if header_idx == -1:
        return []
    return reconcile_with_balance(parse_table(rows[header_idx:], "CSV"))


def reconcile_with_balance(txns: list[Transaction]) -> list[Transaction]:
    """Use the running balance to decide credit vs debit.

    Keywords guess; the balance knows. When a row's amount equals the change
    in balance from its neighbour, the direction of that change is the answer.
    Works for statements listed oldest-first or newest-first.
    """
    rows = [t for t in txns if t.balance]
    if len(rows) < 3:
        return txns

    def amount(t):
        return t.credit or t.debit

    def matches(order):
        hits = 0
        for i in range(1, len(order)):
            if abs(abs(order[i].balance - order[i - 1].balance) - amount(order[i])) < 0.011:
                hits += 1
        return hits

    oldest_first = rows if matches(rows) >= matches(rows[::-1]) else rows[::-1]
    for i in range(1, len(oldest_first)):
        prev, cur = oldest_first[i - 1], oldest_first[i]
        delta = round(cur.balance - prev.balance, 2)
        value = amount(cur)
        if value and abs(abs(delta) - value) < 0.011:
            if delta > 0:
                cur.credit, cur.debit, cur.txn_type = value, 0.0, "CREDIT"
            else:
                cur.debit, cur.credit, cur.txn_type = value, 0.0, "DEBIT"
    return txns


def parse_text_lines(text: str) -> list[Transaction]:
    delimited = parse_delimited(text)
    if len(delimited) >= 1:
        return delimited
    # Narrow columns in a PDF can run together: "02/02/2026UPI/SWIGGY".
    text = re.sub(r"^(\s*\d{1,2}[/-]\d{1,2}[/-]\d{4})(?=[A-Za-z])", r"\1 ", text, flags=re.M)
    txns = []
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    i = 0
    while i < len(lines):
        line = lines[i]
        if SKIP_RE.match(line):
            i += 1
            continue
        if i + 1 < len(lines) and not DATE_PAT.search(lines[i+1][:25]):
            line = line + " " + lines[i+1]
            i += 1
        t = parse_line(line)
        if t and (t.debit > 0 or t.credit > 0):
            txns.append(t)
        i += 1
    return reconcile_with_balance(txns)

# ─────────────────────────── OCR ─────────────────────────────────────────────

def ocr_pdf(pdf_path: str) -> str:
    try:
        from pdf2image import convert_from_path
        import pytesseract
        print("  ⚙ Running OCR (scanned/image PDF)…")
        imgs = convert_from_path(pdf_path, dpi=200)
        return "\n".join(pytesseract.image_to_string(img, config="--psm 6") for img in imgs)
    except Exception as e:
        print(f"  ⚠ OCR failed: {e}")
        return ""

# ─────────────────────────── SLICE PARSER ────────────────────────────────────

# One row: "02 Jan '26 UPI-Debit-1234…-Navi Bill Pay 20260102000000001 -₹379 ₹621.00":
# date, details, reference, the payment (whole rupees have no ".00"; money in has
# no sign) and the balance after it.
SLICE_ROW = re.compile(
    r"^\s*(\d{1,2}\s+[A-Za-z]{3}\s+'?\d{2,4})\s+(\S.*?)\s+\d{13,}\s+"
    r"([+\-−]?)\s*₹\s*([\d,]+(?:\.\d{1,2})?)\s+[\-−]?₹\s*([\d,]+(?:\.\d{1,2})?)\s*$", re.M)


def parse_slice(text: str) -> list[Transaction]:
    txns = []
    rows = list(SLICE_ROW.finditer(text))
    for row, after in zip(rows, rows[1:] + [None]):
        date_raw, desc, sign, amount, balance = row.groups()
        # The lines below a row carry on its details ("…navircbp.recharge@icici").
        more = text[row.end():after.start() if after else len(text)]
        more = re.split(r"Need help\?|Generated on", more)[0]
        value = parse_amount(amount)
        debit = value if sign in ("-", "−") else 0.0
        desc = re.sub(r"\s+", " ", desc).strip()[:160]
        txns.append(Transaction(
            date=norm_date(date_raw), description=desc,
            debit=debit, credit=0.0 if debit else value, balance=parse_amount(balance),
            txn_type="DEBIT" if debit else "CREDIT",
            category=categorise(f"{desc} {more}"),
        ))
    return txns or parse_text_lines(text)

# ─────────────────────────── PAYTM PARSER ────────────────────────────────────

def parse_paytm(text: str) -> list[Transaction]:
    txns = []
    for m in re.finditer(r"([+\-]\s*Rs\.[\d,]+(?:\.\d{2})?)", text):
        amt_str = re.sub(r"\s", "", m.group(1))
        sign    = -1 if amt_str.startswith("-") else 1
        amt     = parse_amount(re.sub(r"[+\-Rs\.₹,]", "", amt_str))
        debit   = amt if sign == -1 else 0.0
        cred    = amt if sign ==  1 else 0.0
        ctx     = text[max(0, m.start()-200):m.start()]
        dm      = DATE_PAT.search(ctx)
        date_raw = norm_date(dm.group(1)) if dm else "2026-02-01"
        desc    = re.sub(r"\s+", " ", ctx[-160:]).strip()
        txns.append(Transaction(
            date=date_raw, description=desc,
            debit=debit, credit=cred, balance=0.0,
            txn_type="DEBIT" if debit > 0 else "CREDIT",
            category=categorise(desc),
        ))
    return txns

# ─────────────────────────── IOB PARSER ──────────────────────────────────────

def parse_iob_pdf(pdf_path: str) -> list[Transaction]:
    """
    IOB format: Date(Value Date) | Particulars | Ref No | Transaction Type | Debit(Rs) | Credit(Rs) | Balance(Rs)
    Columns are fixed: 0=date, 1=desc, 2=ref, 3=type, 4=debit, 5=credit, 6=balance
    The debit/credit cells contain the amount or '-' (not zero).
    Credit/Debit is determined PURELY by which column has the amount.

    Special handling:
    - Date cell may contain "DD-Mon-YY\n(DD-Mon-YY)" — strip the parenthesised part
    - Description cell may wrap across lines — pdfplumber joins with \n, collapse to space
    - Pages 2+ may not have a header row — all rows treated as data
    - The customer info table (2-col, 1-row) at top of first page is skipped
    """
    txns = []
    IOB_COLS = dict(date=0, desc=1, ref=2, txn_type=3, debit=4, credit=5, balance=6)

    def parse_iob_row(row: list) -> Optional[Transaction]:
        if not row or len(row) < 6:
            return None
        rc = [re.sub(r"\s+", " ", str(c or "")).strip() for c in row]

        # Date — strip the "(DD-Mon-YY)" secondary date, take only the primary
        raw_date = rc[IOB_COLS["date"]]
        raw_date = re.sub(r"\(.*?\)", "", raw_date).strip()
        raw_date = raw_date.split("\n")[0].strip()  # extra safety
        if not DATE_PAT.search(raw_date):
            return None

        desc_raw = rc[IOB_COLS["desc"]]
        # Collapse any remaining \n inside the cell
        desc_raw = re.sub(r"\s+", " ", desc_raw).strip()
        desc = desc_raw[:160]
        if not desc or desc.lower() in ("none", "-"):
            return None

        # Skip summary rows
        if re.search(r"^(total|effective|opening|closing|brought|carry)", desc, re.I):
            return None

        debit_raw  = rc[IOB_COLS["debit"]]  if IOB_COLS["debit"]  < len(rc) else "-"
        credit_raw = rc[IOB_COLS["credit"]] if IOB_COLS["credit"] < len(rc) else "-"
        bal_raw    = rc[IOB_COLS["balance"]]if IOB_COLS["balance"] < len(rc) else ""

        debit  = parse_amount(debit_raw)  if debit_raw.strip()  not in ("-","","None") else 0.0
        credit = parse_amount(credit_raw) if credit_raw.strip() not in ("-","","None") else 0.0
        bal    = parse_amount(bal_raw)

        if debit == 0 and credit == 0:
            return None

        # COLUMN-BASED type determination
        txn_type = "CREDIT" if credit > 0 and debit == 0 else "DEBIT"

        return Transaction(
            date=norm_date(raw_date),
            description=desc,
            debit=debit, credit=credit, balance=bal,
            txn_type=txn_type,
            category=categorise(desc),
        )

    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            tables = page.extract_tables() or []
            for table in tables:
                if not table:
                    continue

                # Skip the customer info table (has 2 cols, 1 row)
                if len(table) == 1 and len(table[0]) <= 2:
                    continue

                # Detect if first row is a transaction header or data
                first = table[0] if table else []
                first_str = " ".join(str(c or "").lower() for c in first)
                if re.search(r"date.*value|particulars|debit.*credit|transaction.*type", first_str):
                    data_rows = table[1:]  # skip header row
                else:
                    data_rows = table      # no header on this page — all rows are data

                for row in data_rows:
                    if not row or all(str(c or "").strip() in ("","None","-") for c in row):
                        continue
                    # Skip the totals row (starts with a large comma-formatted number)
                    row_str = " ".join(str(c or "") for c in row)
                    if re.search(r"^\s*\d{1,3},\d{2,3},\d{3}\.\d{2}", row_str):
                        continue
                    t = parse_iob_row(row)
                    if t:
                        txns.append(t)

    return txns

# ─────────────────────────── IDFC FIRST BANK PARSER ─────────────────────────

def parse_idfc_pdf(pdf_path: str) -> list[Transaction]:
    """
    IDFC First Bank table format:
      Date and Time | Value Date | Transaction Details | Ref/Cheque No | Withdrawals(INR) | Deposits(INR) | Balance(INR)
    """
    txns = []

    def clean_bal(v: str) -> float:
        v = re.sub(r"\s*(CR|DR)\s*$", "", str(v or ""), flags=re.I).strip()
        return parse_amount(v)

    def process_idfc_table(table: list):
        local = []
        if not table or len(table) < 2:
            return local

        header_idx = 0
        for i, row in enumerate(table[:3]):
            joined = " ".join(str(c or "").lower() for c in row)
            if "date" in joined and ("withdrawal" in joined or "deposit" in joined):
                header_idx = i + 1
                break

        header = [re.sub(r"\s+", " ", str(c or "")).lower().strip() for c in table[0]]
        col_dt   = next((i for i, h in enumerate(header) if "date" in h and "time" in h), 0)
        col_vd   = next((i for i, h in enumerate(header) if "value" in h), 1)
        col_desc = next((i for i, h in enumerate(header) if "transaction" in h or "detail" in h), 2)
        col_wdl  = next((i for i, h in enumerate(header) if "withdraw" in h), 4)
        col_dep  = next((i for i, h in enumerate(header) if "deposit" in h), 5)
        col_bal  = next((i for i, h in enumerate(header) if "balance" in h), 6)

        for row in table[header_idx:]:
            if not row:
                continue
            rc = [re.sub(r"\s+", " ", str(c or "")).strip() for c in row]
            joined = " ".join(rc).lower()
            if re.search(r"^(opening balance|closing balance|total|page \d|registered|important|customer name|account name|nomination)", joined):
                continue
            if all(c in ("","None","-") for c in rc):
                continue

            raw_date = rc[col_dt] if col_dt < len(rc) else ""
            if not DATE_PAT.search(raw_date) and col_vd < len(rc):
                raw_date = rc[col_vd]
            if not DATE_PAT.search(raw_date):
                dm = DATE_PAT.search(joined)
                if dm:
                    raw_date = dm.group(1)
                else:
                    continue

            desc_raw = rc[col_desc] if col_desc < len(rc) else ""
            desc = re.sub(r"\s+", " ", desc_raw).strip()[:160]
            if not desc or desc.lower() in ("none", "-", "opening balance"):
                continue

            wdl_raw = rc[col_wdl] if col_wdl < len(rc) else ""
            dep_raw = rc[col_dep] if col_dep < len(rc) else ""
            bal_raw = rc[col_bal] if col_bal < len(rc) else ""

            debit  = parse_amount(wdl_raw) if wdl_raw.strip() not in ("-","","None") else 0.0
            credit = parse_amount(dep_raw) if dep_raw.strip() not in ("-","","None") else 0.0
            bal    = clean_bal(bal_raw)

            if debit == 0 and credit == 0:
                continue

            txn_type = "CREDIT" if credit > 0 and debit == 0 else "DEBIT"

            local.append(Transaction(
                date=norm_date(raw_date),
                description=desc,
                debit=debit, credit=credit, balance=bal,
                txn_type=txn_type,
                category=categorise(desc),
            ))
        return local

    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            tables = page.extract_tables(
                {"vertical_strategy": "lines_strict", "horizontal_strategy": "lines_strict"}
            ) or []
            if not tables:
                tables = page.extract_tables(
                    {"vertical_strategy": "lines", "horizontal_strategy": "lines"}
                ) or []

            for table in tables:
                if not table or len(table) < 2:
                    continue
                header_text = " ".join(str(c or "").lower() for c in table[0])
                if not re.search(r"date|withdraw|deposit|transaction", header_text):
                    continue
                txns.extend(process_idfc_table(table))

    if len(txns) == 0:
        with pdfplumber.open(pdf_path) as pdf:
            full_text = "".join(page.extract_text() or "" for page in pdf.pages)
        txns = parse_text_lines(full_text)

    return txns

# ─────────────────────────── MAIN PARSER ─────────────────────────────────────

def parse_pdf(pdf_path: str, full_text: str = "") -> list[Transaction]:
    path = Path(pdf_path)
    if not full_text:
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                full_text += (page.extract_text() or "") + "\n"

    bank   = detect_bank(full_text, path.stem)
    holder = extract_holder(full_text)

    if len(full_text.strip()) < 100:
        full_text = ocr_pdf(pdf_path)
        bank      = detect_bank(full_text, path.stem)
        holder    = extract_holder(full_text)

    print(f"  Bank          : {bank}")

    all_txns: list[Transaction] = []

    if "Paytm" in bank:
        all_txns = parse_paytm(full_text)

    elif "Slice" in bank:
        all_txns = parse_slice(full_text)

    elif "IDFC First" in bank:
        all_txns = parse_idfc_pdf(pdf_path)
        if len(all_txns) < 2:
            all_txns = parse_text_lines(full_text)

    elif "Indian Bank" in bank:
        all_txns = parse_indian_bank_pdf_coords(pdf_path)
        if len(all_txns) < 2:
            all_txns = parse_indian_bank_pdf(pdf_path)
        if len(all_txns) < 2:
            all_txns = parse_text_lines(full_text)

    elif "Indian Overseas" in bank:
        all_txns = parse_iob_pdf(pdf_path)
        if len(all_txns) < 2:
            with pdfplumber.open(pdf_path) as pdf:
                for page in pdf.pages:
                    for table in (page.extract_tables() or []):
                        all_txns.extend(parse_table(table, bank))

    else:
        # Generic path: Kotak, SBI, Canara, Unknown, etc.
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                for table in (page.extract_tables() or []):
                    all_txns.extend(parse_table(table, bank))
        if len(all_txns) < 2:
            all_txns = parse_text_lines(full_text)

    clean = clean_rows(reconcile_with_balance(all_txns))
    for t in clean:
        t.bank = bank
        t.account_holder = holder
        t.source_file = path.name
    print(f"  Transactions  : {len(clean)}")
    return clean


def clean_rows(all_txns: list[Transaction]) -> list[Transaction]:
    """Without repeats, total lines and impossible dates."""
    # The same row read twice has the same running balance. Two equal payments
    # (two ₹20 teas on one day) have different balances, so both stay. Without
    # a balance there is no way to tell, and rows are kept as printed.
    seen: set = set()
    unique = []
    for t in all_txns:
        k = (t.date, t.description[:60], round(t.debit, 2), round(t.credit, 2), round(t.balance, 2))
        if t.balance and k in seen:
            continue
        seen.add(k)
        unique.append(t)

    # Filter junk
    SKIP_DESC = re.compile(
        r"^(opening balance|closing balance|total|brought forward|carry forward|"
        r"nil|n/a|\-+)$", re.I
    )
    clean = []
    for t in unique:
        if t.debit == 0 and t.credit == 0:
            continue
        if SKIP_DESC.match(t.description.strip()):
            continue
        if len(t.description.strip()) < 2:
            if not t.balance:
                continue
            t.description = "Bank credit" if t.txn_type == "CREDIT" else "Bank debit"
        if not _real_date(t.date):  # "31 Feb" is a misread: the row above is closest
            t.date = clean[-1].date if clean else ""
        clean.append(t)
    return clean

# ─────────────────────────── SUMMARY ─────────────────────────────────────────

def print_summary(txns: list[Transaction]):
    if not txns:
        print("\n  ⚠ No transactions found.")
        return
    df = pd.DataFrame([asdict(t) for t in txns])
    tc = df["credit"].sum()
    td = df["debit"].sum()
    net = tc - td
    print("\n" + "═"*62)
    print("  CONSOLIDATED SUMMARY")
    print("═"*62)
    print(f"  Total transactions : {len(df)}")
    print(f"  Credits (income)   : ₹{tc:>14,.2f}")
    print(f"  Debits (expenses)  : ₹{td:>14,.2f}")
    print(f"  Net flow           : ₹{net:>14,.2f}  ({'surplus' if net>=0 else 'deficit'})")
    print()
    print("  Spending by category (top 12):")
    cat = df[df["debit"]>0].groupby("category")["debit"].sum().sort_values(ascending=False).head(12)
    for c, a in cat.items():
        bar = "█" * min(int(a/max(cat.max(),1)*20), 20)
        print(f"    {c:<32} ₹{a:>10,.2f}  {bar}")
    print()
    print("  By bank:")
    for b, g in df.groupby("bank"):
        print(f"    {b:<40} {len(g):>4} txns  CR ₹{g['credit'].sum():>10,.0f}  DR ₹{g['debit'].sum():>10,.0f}")
    print("═"*62)

# ─────────────────────────── EXCEL EXPORT ────────────────────────────────────

def export_excel(txns: list[Transaction], out: str):
    df = pd.DataFrame([asdict(t) for t in txns])
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df.sort_values(["source_file", "date"], inplace=True)
    df["date"] = df["date"].dt.strftime("%Y-%m-%d").fillna("")
    cols = ["date","bank","account_holder","txn_type","category",
            "debit","credit","balance","description","source_file"]
    dfo = df[[c for c in cols if c in df.columns]]
    with pd.ExcelWriter(out, engine="openpyxl") as w:
        dfo.to_excel(w, sheet_name="All Transactions", index=False)
        for bank, g in dfo.groupby("bank"):
            g.to_excel(w, sheet_name=re.sub(r"[^\w ]","",bank)[:28], index=False)
        rows = []
        for bank, g in dfo.groupby("bank"):
            rows.append({
                "Bank": bank,
                "Account Holder": g["account_holder"].iloc[0],
                "Transactions": len(g),
                "Total Credits (₹)": round(g["credit"].sum(), 2),
                "Total Debits (₹)": round(g["debit"].sum(), 2),
                "Net (₹)": round(g["credit"].sum()-g["debit"].sum(), 2),
            })
        pd.DataFrame(rows).to_excel(w, sheet_name="Summary", index=False)
        cat = dfo.groupby("category").agg(
            Transactions=("credit","count"),
            Total_Credit=("credit","sum"),
            Total_Debit=("debit","sum"),
        ).reset_index().sort_values("Total_Debit", ascending=False)
        cat.to_excel(w, sheet_name="By Category", index=False)
        df2 = pd.DataFrame([asdict(t) for t in txns])
        df2["date"] = pd.to_datetime(df2["date"], errors="coerce")
        df2["month"] = df2["date"].dt.to_period("M").astype(str)
        m = df2.groupby("month").agg(
            Transactions=("credit","count"),
            Total_Credit=("credit","sum"),
            Total_Debit=("debit","sum"),
        ).reset_index()
        m.to_excel(w, sheet_name="Monthly Trend", index=False)
    print(f"\n  ✅ Excel saved → {out}")

# ─────────────────────────── CLI ─────────────────────────────────────────────

def collect_pdfs(inputs):
    import glob as _g
    pdfs = []
    for inp in inputs:
        p = Path(inp)
        if p.is_dir():
            pdfs.extend(str(f) for f in p.glob("**/*.pdf"))
        elif p.suffix.lower() == ".pdf" and p.exists():
            pdfs.append(str(p))
        else:
            pdfs.extend(_g.glob(inp))
    return sorted(set(pdfs))

def main():
    ap = argparse.ArgumentParser(description="Universal Indian Bank Statement Parser v3.1")
    ap.add_argument("inputs", nargs="+", help="PDF file(s), glob, or folder")
    ap.add_argument("--output", "-o", default="parsed_statements.xlsx")
    ap.add_argument("--json",    action="store_true")
    ap.add_argument("--no-excel", action="store_true")
    args = ap.parse_args()
    pdfs = collect_pdfs(args.inputs)
    if not pdfs:
        print("❌ No PDFs found.")
        sys.exit(1)
    print(f"\n🔍 Parsing {len(pdfs)} PDF(s)…")
    all_txns = []
    for pdf in pdfs:
        print(f"\n📄 {Path(pdf).name}")
        try:
            all_txns.extend(parse_pdf(pdf))
        except Exception as e:
            print(f"  ⚠ Error: {e}")
    print_summary(all_txns)
    if not args.no_excel and all_txns:
        export_excel(all_txns, args.output)
    if args.json and all_txns:
        jp = args.output.replace(".xlsx", ".json")
        with open(jp, "w") as f:
            json.dump([asdict(t) for t in all_txns], f, indent=2, default=str)
        print(f"  📄 JSON → {jp}")

if __name__ == "__main__":
    main()

# ─────────────────────────── FASTAPI INTEGRATION ─────────────────────────────

PASSWORD_HEADER = "X-Pdf-Password"  # tells the page to ask for the PDF's password


class PdfLocked(Exception):
    """The PDF needs a password ("required"), or the one given is wrong ("wrong")."""


def unlock_pdf(data: bytes, password: str = "") -> bytes:
    """The PDF without its password. Banks lock statements with a date of birth
    or account number. The password is used here once and never stored."""
    from pypdf import PdfReader, PdfWriter
    try:
        reader = PdfReader(io.BytesIO(data))
        if not reader.is_encrypted:
            return data
        if not reader.decrypt(password or ""):
            raise PdfLocked("wrong" if password else "required")
        out = io.BytesIO()
        PdfWriter(clone_from=reader).write(out)
        return out.getvalue()
    except PdfLocked:
        raise
    except Exception:
        return data  # damaged or unusual: let the statement reader try it


def pdf_locked_error(locked: PdfLocked):
    from fastapi import HTTPException
    wrong = str(locked) == "wrong"
    return HTTPException(422, "That password didn't open this PDF. Check it and try again." if wrong
                         else "This PDF is locked. Enter its password to read it.", headers={PASSWORD_HEADER: str(locked)})


def page_count(pdf_path: str) -> int:
    with pdfplumber.open(pdf_path) as pdf:
        return len(pdf.pages)


def parse_bank_pdf_to_finace_format(pdf_path: str) -> dict:
    """
    Parse a bank PDF and return in Finace dashboard format:
    { transactions, total_income, total_expense, transaction_count }
    """
    raw_txns = parse_pdf(pdf_path)
    transactions = []
    for t in raw_txns:
        is_credit = t.txn_type == "CREDIT"
        transactions.append({
            "date":       t.date,
            "desc":       t.description,
            "amount":     round(t.credit if is_credit else -t.debit, 2),
            "raw_amount": round(t.credit if is_credit else t.debit, 2),
            "type":       "Credit" if is_credit else "Debit",
            "cat":        t.category,
            "page":       1,
        })
    total_income  = round(sum(t["raw_amount"] for t in transactions if t["amount"] > 0), 2)
    total_expense = round(sum(t["raw_amount"] for t in transactions if t["amount"] < 0), 2)
    return {
        "transactions":      transactions,
        "total_income":      total_income,
        "total_expense":     total_expense,
        "transaction_count": len(transactions),
        "pages_processed":   page_count(pdf_path),
    }


def get_fastapi_router():
    """Return a FastAPI router with bank statement parsing endpoints."""
    try:
        import logging

        from fastapi import APIRouter, File, UploadFile, Form, HTTPException, Depends
        from starlette.concurrency import run_in_threadpool

        from .auth import get_current_user

        logger = logging.getLogger(__name__)
        max_pdf_bytes = 10 * 1024 * 1024
        max_text_chars = 500_000
        router = APIRouter(dependencies=[Depends(get_current_user)])

        @router.post("/statement/parse-ocr")
        async def parse_ocr(file: UploadFile = File(...), password: str = Form("", max_length=128), current_user: dict = Depends(get_current_user)):
            if not (file.filename or "").lower().endswith(".pdf"):
                raise HTTPException(400, "Only PDF bank statements are supported. Paste CSV/TXT content instead.")
            data = await file.read(max_pdf_bytes + 1)
            if len(data) > max_pdf_bytes:
                raise HTTPException(413, "Statements can be up to 10 MB.")
            if not data.startswith(b"%PDF"):
                raise HTTPException(400, "That file is not a valid PDF.")
            from .statement_jobs import read_for  # local import: it imports this module
            from .reader import CantRead
            try:
                # Reading takes seconds of CPU: never on the event loop.
                result = await run_in_threadpool(read_for, current_user["id"], data, file.filename or "", password)
            except PdfLocked as locked:
                raise pdf_locked_error(locked) from None
            except CantRead as exc:
                raise HTTPException(422, str(exc)) from None
            except Exception:
                logger.exception("Bank statement parsing failed.")
                raise HTTPException(422, "We couldn't read this statement. Try another PDF or paste the transactions as text.") from None
            if not result["transactions"]:
                raise HTTPException(422, "No transactions found in this PDF.")
            return result

        @router.post("/statement/parse-text")
        async def parse_text_ep(text: str = Form(...), current_user: dict = Depends(get_current_user)):
            if not text or len(text.strip()) < 10:
                raise HTTPException(400, "No text provided.")
            if len(text) > max_text_chars:
                raise HTTPException(413, "That text is too long. Paste one statement period at a time.")
            from .statement_jobs import read_for  # local import: it imports this module
            result = await run_in_threadpool(read_for, current_user["id"], text.strip().encode(), "pasted.txt")
            if not result["transactions"]:
                raise HTTPException(422, "No transactions found in pasted text.")
            return result

        return router

    except ImportError:
        return None


# Alias for compatibility with main.py
parse_bank_pdf = parse_bank_pdf_to_finace_format