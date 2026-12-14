"""Bank statement parser: numbers that are not money must never become money."""
from backend import no_real_db  # noqa: F401  (must come first)
import unittest

from backend import bank_parser as bp


def simple(txns):
    return [(t.date, round(t.debit, 2), round(t.credit, 2)) for t in txns]


class MoneyShapeTests(unittest.TestCase):
    def test_money_shapes(self):
        for text in ["650.00", "1,23,456.78", "123,456.78", "₹650", "650.00 Cr", "-650.00", "85000"]:
            self.assertTrue(bp.is_money(text), text)

    def test_not_money(self):
        for text in ["50100123456789", "412345678901", "2026", "01/04/2026", "01.04.2026", "HDFC0001234", "", "-", "12:30"]:
            self.assertFalse(bp.is_money(text), text)


class LineParserTests(unittest.TestCase):
    def test_reference_and_account_numbers_are_ignored(self):
        text = "\n".join([
            "Account Number : 50100123456789   IFSC : HDFC0001234",
            "Statement period 01/04/2026 to 30/04/2026",
            "01/04/2026 UPI/412345678901/SWIGGY/9876543210 650.00 12,350.00",
            "03/04/2026 NEFT CR-ACME PAYROLL-N123456789 85,000.00 97,350.00",
            "05/04/2026 POS 4111XXXXXXXX1234 AMAZON 2,499.00 94,851.00",
        ])
        txns = bp.parse_text_lines(text)
        self.assertEqual(simple(txns), [
            ("2026-04-01", 650.0, 0.0),
            ("2026-04-03", 0.0, 85000.0),
            ("2026-04-05", 2499.0, 0.0),
        ])
        self.assertTrue(all(t.balance < 200000 for t in txns))

    def test_balance_decides_direction_without_keywords(self):
        text = "\n".join([
            "01-04-2026 Opening transfer 1,000.00 10,000.00",
            "02-04-2026 Kumar 500.00 10,500.00",
            "03-04-2026 Store 200.00 10,300.00",
            "04-04-2026 Ravi 1,200.00 11,500.00",
        ])
        txns = bp.parse_text_lines(text)
        self.assertEqual([(t.debit, t.credit) for t in txns[1:]], [(0.0, 500.0), (200.0, 0.0), (0.0, 1200.0)])

    def test_newest_first_statements(self):
        text = "\n".join([
            "04-04-2026 Ravi 1,200.00 11,500.00",
            "03-04-2026 Store 200.00 10,300.00",
            "02-04-2026 Kumar 500.00 10,500.00",
            "01-04-2026 Start 1,000.00 10,000.00",
        ])
        txns = {t.description: t for t in bp.parse_text_lines(text)}
        self.assertEqual(txns["Ravi"].credit, 1200.0)
        self.assertEqual(txns["Store"].debit, 200.0)
        self.assertEqual(txns["Kumar"].credit, 500.0)

    def test_explicit_cr_dr_suffix(self):
        t = bp.parse_line("10 Apr 2026 Transfer from Anil 2,000.00 Cr 14,000.00 Cr")
        self.assertEqual((t.debit, t.credit), (0.0, 2000.0))


class DelimitedTests(unittest.TestCase):
    def test_csv_with_withdrawal_and_deposit_columns(self):
        text = (
            "Date,Narration,Chq/Ref No,Withdrawal Amt,Deposit Amt,Closing Balance\n"
            "01/04/2026,UPI-SWIGGY-412345678901,412345678901,650.00,,12350.00\n"
            "02/04/2026,SALARY ACME,N123456789,,\"85,000.00\",\"97,350.00\"\n"
            "2026-04-03,ATM WDL,000123,2000.00,,95350.00\n"
        )
        self.assertEqual(simple(bp.parse_text_lines(text)), [
            ("2026-04-01", 650.0, 0.0),
            ("2026-04-02", 0.0, 85000.0),
            ("2026-04-03", 2000.0, 0.0),
        ])

    def test_csv_year_never_merges_with_amount(self):
        text = "Date,Description,Debit,Credit,Balance\n05/04/2026,Zomato,480.00,,9520.00\n"
        txns = bp.parse_text_lines(text)
        self.assertEqual(simple(txns), [("2026-04-05", 480.0, 0.0)])

    def test_csv_with_single_amount_and_type_columns(self):
        text = (
            "Txn Date,Description,Amount,Dr/Cr,Balance\n"
            "01/04/2026,Swiggy,650.00,DR,9350.00\n"
            "02/04/2026,Refund,150.00,CR,9500.00\n"
        )
        self.assertEqual(simple(bp.parse_text_lines(text)), [
            ("2026-04-01", 650.0, 0.0),
            ("2026-04-02", 0.0, 150.0),
        ])


class TableTests(unittest.TestCase):
    def test_headerless_summary_table_is_not_transactions(self):
        table = [
            ["Customer", "A KUMAR", "Account No", "50100123456789", "01/04/2026"],
            ["Branch", "CHENNAI", "IFSC", "HDFC0001234", "30/04/2026"],
        ]
        self.assertEqual(bp.parse_table(table, "Unknown"), [])

    def test_reference_column_is_not_a_debit(self):
        table = [
            ["Date", "Description", "Ref No", "Debit", "Credit", "Balance"],
            ["01/04/2026", "UPI SWIGGY", "412345678901", "650.00", "", "12,350.00"],
        ]
        self.assertEqual(simple(bp.parse_table(table, "Unknown")), [("2026-04-01", 650.0, 0.0)])


if __name__ == "__main__":
    unittest.main()
