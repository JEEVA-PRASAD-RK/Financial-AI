"""Statement files in many bank layouts (all made up), and the check against the bank's balance."""
from backend import no_real_db  # noqa: F401  (must come first)
import io
import unittest
import zipfile
from pathlib import Path

from backend import bank_parser as bp
from backend import reader, sample_statements as samples


def got(result):
    return [(r["date"], r["amount"]) for r in result["transactions"]]


def wanted(repeat=1, newest_first=False):
    out = [(r["date"].isoformat(), r["amount"]) for r in samples.rows(repeat)]
    return out[::-1] if newest_first else out


class LayoutTests(unittest.TestCase):
    def test_every_bank_layout_is_read_completely_and_matches(self):
        for name, (make, bank) in samples.SAMPLES.items():
            with self.subTest(name):
                result = reader.read(make(), name)
                self.assertEqual(got(result), wanted(newest_first="baroda" in name))
                self.assertEqual(result["bank"], bank)
                self.assertEqual(result["trust"]["status"], "matched", result["trust"])
                self.assertNotIn("KKBK", result["bank"])

    def test_old_excel_file(self):
        data = (Path(__file__).parent / "samples" / "made_up_indusind.xls").read_bytes()
        result = reader.read(data, "statement.xls")
        self.assertEqual((got(result), result["bank"], result["kind"]), (wanted(), "IndusInd Bank", "xls"))

    def test_long_statements_over_many_pages(self):
        for make, name in ((samples.hdfc_pdf, "hdfc"), (samples.sbi_pdf, "sbi")):
            seen = []
            result = reader.read(make(5), name + ".pdf", progress=lambda done, total: seen.append((done, total)))
            self.assertEqual(got(result), wanted(5), name)
            self.assertGreater(result["pages_processed"], 1)
            self.assertEqual(seen[-1][0], seen[-1][1])

    def test_details_are_whole_and_hold_no_numbers_from_other_columns(self):
        first = reader.read(samples.hdfc_pdf(), "hdfc.pdf")["transactions"][0]
        self.assertTrue(first["desc"].startswith("UPI-SWIGGY LIMITED-SWIGGY.RZP@KKBK"))
        self.assertTrue(first["desc"].endswith("FOOD ORDER 2"))
        self.assertEqual(first["cat"], "Food & Dining")

    def test_two_equal_payments_on_one_day_both_stay(self):
        rows = [r for r in reader.read(samples.axis_pdf(), "axis.pdf")["transactions"] if r["amount"] == -120]
        self.assertEqual(len(rows), 2)


class TrustTests(unittest.TestCase):
    def csv(self, rows):
        return ("Date,Narration,Withdrawal,Deposit,Balance\n" + "\n".join(rows)).encode()

    def test_a_missing_row_is_pointed_at(self):
        result = reader.read(self.csv(["01/04/2026,A SHOP,100.00,,900.00", "02/04/2026,B SHOP,50.00,,850.00",
                                       "04/04/2026,C SHOP,10.00,,640.00", "05/04/2026,D SHOP,40.00,,600.00"]), "x.csv")
        self.assertEqual(result["trust"]["status"], "check")
        self.assertEqual([d["index"] for d in result["trust"]["doubtful"]], [2])

    def test_no_balance_means_we_say_so(self):
        result = reader.read(samples.card_csv(), "card.csv")
        self.assertEqual((got(result), result["trust"]["status"]), (wanted(), "unknown"))

    def test_rows_the_reader_skipped_are_noticed(self):
        text = "\n".join(f"0{d}/04/2026 SHOP {d} 10.00 {900 - d * 10}.00" for d in range(1, 9))
        txns = bp.parse_text_lines(text)[:4]  # only half was read, and that half fits
        report = reader.trust_report(txns, text)
        self.assertEqual(report["status"], "check")
        self.assertIn("about 8", report["message"])

    def test_bank_counts_and_closing_balance(self):
        txns = bp.parse_text_lines("01/04/2026 SHOP 10.00 990.00\n02/04/2026 SHOP 10.00 980.00\n03/04/2026 SHOP 10.00 970.00")
        self.assertEqual(reader.trust_report(txns, "Closing Balance 970.00")["status"], "matched")
        self.assertIn("closing", reader.trust_report(txns, "Closing Balance 500.00")["message"])
        self.assertIn("opening", reader.trust_report(txns, "Opening Balance 2,000.00")["message"])
        summary = "Opening Balance Dr Count Cr Count Debits Credits Closing Bal\n1,000.00 4 0 40.00 0.00 960.00"
        self.assertIn("counts 4", reader.trust_report(txns, summary)["message"])

    def test_overdraft_balances(self):
        result = reader.read(self.csv(["01/04/2026,A SHOP,600.00,,100.00 Dr", "02/04/2026,B SHOP,50.00,,150.00 Dr", "03/04/2026,SALARY,,500.00,350.00 Cr"]), "x.csv")
        self.assertEqual((result["trust"]["status"], got(result)[-1]), ("matched", ("2026-04-03", 500.0)))


class ColumnTests(unittest.TestCase):
    def test_unknown_headings_are_worked_out_from_the_balance(self):
        result = reader.read(samples.odd_headings_csv(), "odd.csv")
        self.assertEqual(got(result), wanted())
        self.assertEqual(result["layout"]["header"], ["When", "What", "Paid", "Got", "Now"])
        self.assertEqual(result["bank"], "")

    NO_BALANCE = b"When,What,Out,In\n01/04/2026,TEA SHOP,20.00,\n02/04/2026,SALARY,,500.00\n03/04/2026,BOOKS,90.00,\n"

    def test_a_person_says_it_once_and_it_is_remembered(self):
        first = reader.read(self.NO_BALANCE, "a.csv")
        self.assertEqual(first["transactions"], [])
        layout = first["layout"]
        self.assertEqual(layout["rows"][0], ["01/04/2026", "TEA SHOP", "20.00", ""])
        columns = {"signature": layout["signature"], "date": 0, "desc": 1, "debit": 2, "credit": 3}
        right = [("2026-04-01", -20.0), ("2026-04-02", 500.0), ("2026-04-03", -90.0)]
        self.assertEqual(got(reader.read(self.NO_BALANCE, "a.csv", columns=columns)), right)
        later = reader.read(self.NO_BALANCE, "b.csv", layouts={layout["signature"]: columns})
        self.assertEqual((got(later), later["layout"]["remembered"]), (right, True))

    def test_a_pdf_column_can_be_corrected(self):
        layout = reader.read(samples.hdfc_pdf(), "h.pdf")["layout"]
        swapped = {**layout["columns"], "debit": layout["columns"]["credit"], "credit": layout["columns"]["debit"], "balance": -1, "signature": layout["signature"]}
        self.assertEqual(got(reader.read(samples.hdfc_pdf(), "h.pdf", columns=swapped)), [(d, -a) for d, a in wanted()])

    def test_silly_columns_are_refused(self):
        for bad in (None, [], {"date": 0}, {"date": 99, "debit": 1}, {"date": True, "debit": 1}, {"date": "0", "debit": 1}):
            self.assertIsNone(reader.clean_columns(bad, 4), bad)


class FileTests(unittest.TestCase):
    def test_wrong_or_locked_files_get_a_reason(self):
        big = io.BytesIO()
        with zipfile.ZipFile(big, "w", zipfile.ZIP_DEFLATED) as z:
            for i in range(13):
                z.writestr(f"xl/{i}.xml", b"0" * 10_000_000)
        for data, name, word in ((b"hello", "a.pdf", "real PDF"), (b"PK\x03\x04junk", "a.xlsx", "damaged"), (b"\x00\x01\x02" * 99, "a.csv", "kind of file"),
                                 (b"\xd0\xcf\x11\xe0" + "EncryptedPackage".encode("utf-16-le"), "a.xls", "password"), (big.getvalue(), "a.xlsx", "too big")):
            with self.assertRaises(reader.CantRead) as caught:
                reader.read(data, name)
            self.assertIn(word, str(caught.exception))

    def test_bank_is_read_from_the_heading_not_from_the_rows(self):
        text = "My Bank Ltd\nDate Narration Debit Credit Balance\n01/04/2026 UPI KKBK0001234 kotak mahindra 10.00 90.00"
        self.assertEqual(bp.detect_bank(text, "statement"), "Unknown Bank")
        self.assertEqual(bp.detect_bank("Union Bank of India\nIFSC UBIN0512345", ""), "Union Bank of India")
        self.assertEqual(bp.detect_bank("South Indian Bank Ltd", ""), "South Indian Bank")

    def test_excel_numbers_keep_their_meaning(self):
        self.assertEqual([reader.cell_text(v) for v in (None, 650, 1234.5, 25_000_000, 412345678901, 0.0)],
                         ["", "650", "1,234.50", "25,000,000.00", "412345678901", "0"])


if __name__ == "__main__":
    unittest.main()
