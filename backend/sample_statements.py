"""Made-up bank statements that look like the real layouts, for the tests.

Nobody's data: the names, accounts and payments are invented here. Each
layout copies how that bank prints its rows (where the columns stand, how
dates and amounts are written, which lines wrap), because that is what makes
a statement hard to read.

    python -m backend.sample_statements <folder>   writes them to look at
"""

from __future__ import annotations

import csv
import io
import sys
from datetime import date
from pathlib import Path

OPENING = 25_000.00
# (day of April 2026, details, amount: minus = money out)
PAYMENTS = [
    (1, "UPI-SWIGGY LIMITED-SWIGGY.RZP@KKBK-KKBK0000958-609112345601-FOOD ORDER 2", -386.50),
    (1, "NEFT CR-CITI0000001-ACME SOFTWARE PVT LTD-SALARY MAR 2026-CITIN26123456789", 52_000.00),
    (3, "ACH D- BAJAJ FINANCE LTD-4012345678", -4_500.00),
    (3, "UPI-RAMESH STORES-PAYTMQR28100@PTYS-YESB0PTMUPI-609312345602-UPI", -120.00),
    (3, "UPI-RAMESH STORES-PAYTMQR28100@PTYS-YESB0PTMUPI-609312345603-UPI", -120.00),
    (5, "ATW-416021XXXXXX1234-S1ACHN12-CHENNAI", -10_000.00),
    (7, "IMPS-609712345604-PRIYA S-IDIB-XXXXXXX4321-RENT SHARE", 7_500.00),
    (8, "UPI-TANGEDCO-TNEB.BILLDESK@HDFCBANK-HDFC0000001-609812345605-BILL", -1_432.00),
    (12, "POS 416021XXXXXX1234 MORE SUPERMARKET", -2_318.75),
    (15, "INTEREST PAID TILL 31-MAR-2026", 212.00),
    (18, "UPI-IRCTC-IRCTCUTS@PAYTM-609112345606-TICKET", -965.40),
    (21, "EMI 40213345 CHQ S402133451 0426", -8_750.00),
    (25, "UPI-NETFLIX-NETFLIXUPI.PAYU@HDFCBANK-HDFC0000499-609512345607-MANDATE", -649.00),
    (30, "UPI-ZEPTO-ZEPTO@ICICI-ICIC0000001-612012345608-GROCERIES", -842.30),
]


def rows(repeat: int = 1) -> list[dict]:
    """The payments with their running balance, oldest first; repeat fills more pages."""
    out, balance = [], OPENING
    for month in range(repeat):
        for day, text, amount in PAYMENTS:
            balance = round(balance + amount, 2)
            out.append({"date": date(2026, 4 + month, day), "text": text, "amount": amount, "balance": balance})
    return out


def inr(value: float) -> str:
    """12,34,567.80"""
    whole, paise = f"{abs(value):.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    while len(head) > 2:
        tail = head[-2:] + "," + tail
        head = head[:-2]
    return f"{head + ',' if head else ''}{tail}.{paise}"


def _wrap(text: str, width: int) -> list[str]:
    out = []
    while text:
        cut = text.rfind(" ", 0, width + 1) if len(text) > width else len(text)
        if cut < width // 2:
            cut = min(width, len(text))
        out.append(text[:cut].strip())
        text = text[cut:].strip()
    return out


class _Page:
    def __init__(self, size=7.5):
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas
        self.buffer = io.BytesIO()
        self.pdf = canvas.Canvas(self.buffer, pagesize=A4)
        self.height, self.size, self.y = A4[1], size, 40
        self.pdf.setFont("Helvetica", size)

    def put(self, x, text, right=False, centre=False, dy=0):
        draw = self.pdf.drawRightString if right else self.pdf.drawCentredString if centre else self.pdf.drawString
        draw(x, self.height - self.y - dy, text)

    def down(self, by=10):
        self.y += by

    def next_page(self):
        self.pdf.showPage()
        self.pdf.setFont("Helvetica", self.size)
        self.y = 40

    def line(self, y=None):
        y = self.height - (self.y if y is None else y)
        self.pdf.line(30, y, 570, y)

    def done(self) -> bytes:
        self.pdf.save()
        return self.buffer.getvalue()


def hdfc_pdf(repeat: int = 1) -> bytes:
    """No ruled rows, details wrap below the date, two-digit years, a summary with counts."""
    p, data = _Page(), rows(repeat)

    def heading():
        p.put(30, "HDFC BANK LIMITED"); p.down()
        p.put(30, "A SAMPLE PERSON"); p.put(350, "Account No : 50100123456789"); p.down()
        p.put(30, "12 MADE UP STREET CHENNAI 600001"); p.put(350, "RTGS/NEFT IFSC : HDFC0001234  MICR : 600240001"); p.down()
        p.put(30, "Statement of account   From : 01/04/2026  To : 30/04/2026"); p.down(16)
        for x, text in ((34, "Date"), (120, "Narration"), (272, "Chq./Ref.No."), (342, "Value Dt"), (385, "Withdrawal Amt."), (455, "Deposit Amt."), (520, "Closing Balance")):
            p.put(x, text)
        p.down(14)
    heading()
    for i, r in enumerate(data):
        if p.y > 760:
            p.put(30, "HDFC BANK LIMITED *Closing balance includes funds earmarked for hold and uncleared funds", dy=20)
            p.next_page()
            heading()
        parts = _wrap(r["text"], 36)
        p.put(32, r["date"].strftime("%d/%m/%y")); p.put(70, parts[0]); p.put(272, f"00006{i:011d}"); p.put(342, r["date"].strftime("%d/%m/%y"))
        p.put(440 if r["amount"] < 0 else 505, inr(r["amount"]), right=True); p.put(573, inr(r["balance"]), right=True)
        p.down(9)
        for part in parts[1:]:
            p.put(70, part); p.down(9)
        p.down(2)
    out = [r for r in data if r["amount"] < 0]
    p.down(30)
    p.put(30, "STATEMENT SUMMARY :-"); p.down()
    p.put(30, "Opening Balance  Dr Count  Cr Count  Debits  Credits  Closing Bal"); p.down()
    p.put(30, f"{inr(OPENING)} {len(out)} {len(data) - len(out)} {inr(sum(r['amount'] for r in out))} "
              f"{inr(sum(r['amount'] for r in data if r['amount'] > 0))} {inr(data[-1]['balance'])}")
    return p.done()


def icici_pdf() -> bytes:
    """Serial numbers, two date columns, and the date printed at the middle of wrapped details."""
    p = _Page()
    p.put(30, "ICICI Bank"); p.down(); p.put(30, "Statement of Transactions in Saving Account no. XXXXXXXX4321 in INR for the period April 1 - April 30"); p.down()
    p.put(30, "A SAMPLE PERSON   IFSC Code: ICIC0001234"); p.down(20)
    for x, text in ((30, "S No."), (62, "Value Date"), (112, "Transaction Date"), (182, "Cheque Number"), (245, "Transaction Remarks"), (385, "Withdrawal"), (450, "Deposit"), (520, "Balance (INR )")):
        p.put(x, text)
    p.down(9); p.put(385, "Amount (INR )"); p.put(450, "Amount (INR )"); p.down(14)
    for i, r in enumerate(rows(), 1):
        parts = _wrap(r["text"], 30)
        middle = len(parts) // 2
        for n, part in enumerate(parts):
            p.put(245, part)
            if n == middle:
                d = r["date"].strftime("%d/%m/%Y")
                p.put(34, str(i)); p.put(62, d); p.put(112, d); p.put(190, "-")
                p.put(430, inr(r["amount"]) if r["amount"] < 0 else "0.00", right=True); p.put(498, inr(r["amount"]) if r["amount"] > 0 else "0.00", right=True)
                p.put(565, inr(r["balance"]), right=True)
            p.down(9)
        p.down(5)
    p.down(30); p.put(30, "Legends used: MMT/IMPS - Instant Payment, ATW - Cash withdrawal")
    return p.done()


def axis_pdf() -> bytes:
    """Opening balance, totals and closing balance as rows of the table."""
    p, data = _Page(), rows()
    p.put(30, "A SAMPLE PERSON"); p.down(); p.put(30, "IFSC Code :UTIB0001234   MICR Code :600211002"); p.down()
    p.put(30, "Statement of Axis Account No :912010012345678 for the period (From : 01-04-2026 To : 30-04-2026)"); p.down(18)
    for x, text in ((35, "Tran Date"), (90, "Chq No"), (190, "Particulars"), (375, "Debit"), (440, "Credit"), (500, "Balance"), (545, "Init. Br")):
        p.put(x, text)
    p.down(14); p.put(130, "OPENING BALANCE"); p.put(532, inr(OPENING), right=True); p.down(12)
    for r in data:
        parts = _wrap(r["text"], 45)
        p.put(35, r["date"].strftime("%d-%m-%Y")); p.put(130, parts[0])
        p.put(400 if r["amount"] < 0 else 466, inr(r["amount"]), right=True); p.put(532, inr(r["balance"]), right=True); p.put(555, "2451")
        p.down(9)
        for part in parts[1:]:
            p.put(130, part); p.down(9)
        p.down(3)
    p.put(130, "TRANSACTION TOTAL"); p.put(400, inr(sum(r["amount"] for r in data if r["amount"] < 0)), right=True)
    p.put(466, inr(sum(r["amount"] for r in data if r["amount"] > 0)), right=True); p.down(10)
    p.put(130, "CLOSING BALANCE"); p.put(532, inr(data[-1]["balance"]), right=True)
    return p.done()


def sbi_pdf(repeat: int = 1) -> bytes:
    """A ruled table; "1 Apr 2026" wraps inside its narrow cell; later pages have no heading."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle
    small = getSampleStyleSheet()["Normal"].clone("small", fontSize=7, leading=8, wordWrap="CJK")
    body = [["Txn Date", "Value\nDate", "Description", "Ref No./Cheque\nNo.", "Debit", "Credit", "Balance"]]
    for r in rows(repeat):
        d = f"{r['date'].day} {r['date']:%b}\n{r['date'].year}"
        body.append([d, d, Paragraph(("TO TRANSFER-" if r["amount"] < 0 else "BY TRANSFER-") + r["text"], small), Paragraph("TRANSFER TO 4897691162095", small),
                     inr(r["amount"]) if r["amount"] < 0 else "", inr(r["amount"]) if r["amount"] > 0 else "", inr(r["balance"])])
    table = Table(body, colWidths=[40, 40, 170, 90, 60, 60, 65])
    table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black), ("FONTSIZE", (0, 0), (-1, -1), 7), ("ALIGN", (4, 0), (-1, -1), "RIGHT")]))
    out = io.BytesIO()
    normal = getSampleStyleSheet()["Normal"]
    SimpleDocTemplate(out, pagesize=A4, topMargin=30, bottomMargin=30).build([
        Paragraph("State Bank of India", normal), Paragraph("Account Name : A SAMPLE PERSON", normal), Paragraph("IFS Code : SBIN0001234", normal),
        Paragraph(f"Balance as on 1 Apr 2026 : {inr(OPENING)}", normal), table])
    return out.getvalue()


def baroda_pdf() -> bytes:
    """Newest first, "Cr" glued to the balance."""
    p = _Page()
    p.put(30, "Bank of Baroda"); p.down(); p.put(30, "Account Statement  A SAMPLE PERSON  IFSC CODE: BARB0MADEUP"); p.down(18)
    for x, text in ((35, "DATE"), (130, "NARRATION"), (290, "CHQ.NO."), (345, "WITHDRAWAL(DR)"), (430, "DEPOSIT(CR)"), (505, "BALANCE(INR)")):
        p.put(x, text)
    p.down(14)
    for r in reversed(rows()):
        parts = _wrap(r["text"], 40)
        p.put(35, r["date"].strftime("%d-%m-%Y")); p.put(95, parts[0]); p.put(410 if r["amount"] < 0 else 482, inr(r["amount"]), right=True); p.put(565, inr(r["balance"]) + "Cr", right=True)
        p.down(9)
        for part in parts[1:]:
            p.put(95, part); p.down(9)
        p.down(2)
    return p.done()


def union_pdf() -> bytes:
    """One amount column that says (Dr) or (Cr)."""
    p = _Page()
    p.put(30, "Union Bank of India"); p.down(); p.put(30, "Statement of Account   IFSC : UBIN0512345"); p.down(18)
    for x, text in ((35, "Date"), (95, "Tran Id"), (170, "Remarks"), (400, "Amount(Rs.)"), (490, "Balance(Rs.)")):
        p.put(x, text)
    p.down(14)
    for i, r in enumerate(rows()):
        p.put(35, r["date"].strftime("%d/%m/%Y")); p.put(95, f"S{i + 81234567}"); p.put(170, r["text"][:48])
        p.put(460, f"{inr(r['amount'])} ({'Dr' if r['amount'] < 0 else 'Cr'})", right=True); p.put(555, f"{inr(r['balance'])} (Cr)", right=True); p.down(12)
    return p.done()


# ── Excel, web pages and text ───────────────────────────────────────────────
def icici_xlsx() -> bytes:
    """The heading stands far down, columns start at B, zeros in the empty amount cells."""
    import openpyxl
    book = openpyxl.Workbook()
    s = book.active
    s["B2"] = "DETAILED STATEMENT"
    s["B5"], s["D5"] = "Account Number", "000012345678 ( INR ) - A SAMPLE PERSON"
    s["B7"], s["D7"], s["E7"], s["F7"] = "Transaction Date from", "01/04/2026", "to", "30/04/2026"
    s["B10"] = "Statement of Transactions in Savings Account"
    for c, text in enumerate(["S No.", "Value Date", "Transaction Date", "Cheque Number", "Transaction Remarks", "Withdrawal Amount(INR)", "Deposit Amount(INR)", "Balance(INR)"], 2):
        s.cell(row=13, column=c, value=text)
    for i, r in enumerate(rows(), 1):
        d = r["date"].strftime("%d/%m/%Y")
        for c, value in enumerate([i, d, d, "-", r["text"], max(-r["amount"], 0.0), max(r["amount"], 0.0), r["balance"]], 2):
            s.cell(row=13 + i, column=c, value=value)
    s.cell(row=30, column=2, value="Legends Used in Account Statement")
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def kotak_xlsx() -> bytes:
    """Real Excel dates and one signed "Debit/Credit" column."""
    import openpyxl
    book = openpyxl.Workbook()
    s = book.active
    s.append(["Kotak Mahindra Bank"]); s.append(["IFSC Code", "KKBK0001234"]); s.append([])
    s.append(["#", "TRANSACTION DATE", "VALUE DATE", "TRANSACTION DETAILS", "CHQ / REF NO.", "DEBIT/CREDIT(₹)", "BALANCE(₹)"])
    for i, r in enumerate(rows(), 1):
        s.append([i, r["date"], r["date"], r["text"], f"UPI-{609100000000 + i}", r["amount"], r["balance"]])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def sbi_xls_text() -> bytes:
    """SBI's ".xls" is really text with tabs."""
    lines = ["Account Name       :\tMr. A SAMPLE PERSON", "IFS Code           :\t_SBIN0001234", "Start Date         :\t1 Apr 2026", "",
             "Txn Date\tValue Date\tDescription\tRef No./Cheque No.\t        Debit\tCredit\tBalance"]
    for r in rows():
        d = f"{r['date'].day} {r['date']:%b} {r['date'].year}"
        lines.append(f"{d}\t{d}\t   {r['text']}\t\t{inr(r['amount']) if r['amount'] < 0 else ' '}\t{inr(r['amount']) if r['amount'] > 0 else ' '}\t{inr(r['balance'])}")
    lines.append("**This is a computer generated statement and does not require a signature")
    return "\r\n".join(lines).encode()


def html_xls() -> bytes:
    """A web page saved as ".xls", as several banks do."""
    body = "".join(f"<tr><td>{r['date']:%d-%b-%Y}</td><td>{r['text'].replace('&', '&amp;')}</td><td>{inr(r['amount']) if r['amount'] < 0 else '&nbsp;'}</td>"
                   f"<td>{inr(r['amount']) if r['amount'] > 0 else '&nbsp;'}</td><td>{inr(r['balance'])}</td></tr>" for r in rows())
    return ("<html><head><style>td{border:1px}</style></head><body><table><tr><td colspan=5>Punjab National Bank</td></tr>"
            "<tr><th>Txn Date</th><th>Description</th><th>Dr Amount</th><th>Cr Amount</th><th>Balance</th></tr>" + body + "</table></body></html>").encode()


def hdfc_txt() -> bytes:
    """HDFC's "delimited" file: spaces around every value, commas inside the narration."""
    lines = ["", "  Date     ,Narration                          ,Value Dat,Debit Amount       ,Credit Amount      ,Chq/Ref Number   ,Closing Balance"]
    for r in rows():
        d = r["date"].strftime("%d/%m/%y")
        text = r["text"].replace("POS ", "POS, ")
        lines.append(f" {d}  ,{text}  ,{d} ,{max(-r['amount'], 0):>12.2f} ,{max(r['amount'], 0):>12.2f} ,0000609112345601 ,{r['balance']:>12.2f}  ")
    return "\r\n".join(lines).encode()


def card_csv() -> bytes:
    """A credit card export: no running balance at all."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Transaction Date", "Details", "Amount (INR)", "Type"])
    for r in rows():
        writer.writerow([r["date"].strftime("%d/%m/%Y"), r["text"], inr(r["amount"]), "DR" if r["amount"] < 0 else "CR"])
    return out.getvalue().encode()


def odd_headings_csv(swap: bool = False) -> bytes:
    """Headings Finace can't know, so a person has to say which column is which."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["When", "What", "Paid", "Got", "Now"])
    for r in rows():
        writer.writerow([r["date"].strftime("%d/%m/%Y"), r["text"], inr(r["amount"]) if r["amount"] < 0 else "", inr(r["amount"]) if r["amount"] > 0 else "", inr(r["balance"])])
    return out.getvalue().encode()


SAMPLES = {
    "hdfc.pdf": (hdfc_pdf, "HDFC Bank"), "icici.pdf": (icici_pdf, "ICICI Bank"), "axis.pdf": (axis_pdf, "Axis Bank"), "sbi.pdf": (sbi_pdf, "SBI"),
    "baroda.pdf": (baroda_pdf, "Bank of Baroda"), "union.pdf": (union_pdf, "Union Bank of India"), "icici.xlsx": (icici_xlsx, "ICICI Bank"),
    "kotak.xlsx": (kotak_xlsx, "Kotak Mahindra Bank"), "sbi.xls": (sbi_xls_text, "SBI"), "pnb.xls": (html_xls, "Punjab National Bank"),
    "hdfc.txt": (hdfc_txt, "HDFC Bank"),
}

if __name__ == "__main__":
    folder = Path(sys.argv[1] if len(sys.argv) > 1 else "samples")
    folder.mkdir(parents=True, exist_ok=True)
    for name, (make, _) in SAMPLES.items():
        (folder / name).write_bytes(make())
    print(f"{len(SAMPLES)} files in {folder}")
