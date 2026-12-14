"""Passkeys, background reading, the separate jobs process."""
from backend import no_real_db  # noqa: F401  (must come first)
import base64
import json
import unittest
from unittest import mock

from fastapi import HTTPException
from starlette.requests import Request

from backend import jobs, passkeys, reader, sample_statements, statement_jobs


def request(origin="http://localhost:5517"):
    return Request({"type": "http", "method": "POST", "path": "/", "headers": [(b"origin", origin.encode())], "client": ("127.0.0.1", 1)})


class PasskeyTests(unittest.TestCase):
    def test_only_our_own_website_name(self):
        self.assertEqual(passkeys._site(request()), ("http://localhost:5517", "localhost"))
        for bad in ("https://evil.test", "http://127.0.0.1:5517", "", "http://localhost:5517.evil.test"):
            with self.assertRaises(HTTPException):
                passkeys._site(request(bad))

    def answer(self, challenge=b"x" * 32):
        data = base64.urlsafe_b64encode(json.dumps({"type": "webauthn.get", "challenge": base64.urlsafe_b64encode(challenge).decode().rstrip("=")}).encode())
        return {"id": "AAAA", "rawId": "AAAA", "response": {"clientDataJSON": data.decode().rstrip("=")}}

    def take(self, rows, user_id, credential=None):
        ran = []

        class Cur:
            def execute(self, sql, params=()): ran.append(sql.split()[0])
            def fetchall(self): return rows

        class Tx:
            def __enter__(self): return Cur()
            def __exit__(self, *a): return False
        with mock.patch("backend.db.transaction", return_value=Tx()):
            return passkeys._take_challenge(credential or self.answer(), user_id), ran

    def test_a_question_works_once_and_only_for_its_person(self):
        challenge, ran = self.take([{"user_id": None}], None)
        self.assertEqual((challenge, ran), (b"x" * 32, ["SELECT", "DELETE"]))
        for rows, user_id in (([], None), ([{"user_id": 5}], None), ([{"user_id": None}], 5), ([{"user_id": 5}], 6)):
            with self.assertRaises(HTTPException):
                self.take(rows, user_id)

    def test_rubbish_is_refused_politely(self):
        for bad in ({}, {"response": {}}, {"response": {"clientDataJSON": "%%%"}}, {"response": None}):
            with self.assertRaises(HTTPException) as caught:
                self.take([{"user_id": None}], None, bad or {"x": 1})
            self.assertEqual(caught.exception.status_code, 400)


class ReadingTests(unittest.TestCase):
    def setUp(self):
        self.saved, self.counted = [], []

        def execute(sql, params=(), fetch=False):
            if "INTO statement_layouts" in sql:
                self.saved.append(params)
            elif "INTO parse_stats" in sql:
                self.counted.append(params)
            return [] if fetch else 1
        p = mock.patch("backend.db.execute", side_effect=execute)
        p.start()
        self.addCleanup(p.stop)

    def test_counts_hold_nothing_personal(self):
        statement_jobs.read_for(7, sample_statements.hdfc_pdf(), "A Person April.pdf")
        statement_jobs.read_for(7, sample_statements.card_csv(), "card.csv")
        with self.assertRaises(reader.CantRead):
            statement_jobs.read_for(7, b"nope", "x.pdf")
        self.assertEqual(self.counted, [("HDFC Bank", "pdf", "matched"), ("Unknown", "csv", "unknown"), ("Unknown", "pdf", "refused")])

    def test_corrected_columns_are_remembered_only_when_they_worked(self):
        data = b"When,What,Out,In\n01/04/2026,TEA SHOP,20.00,\n02/04/2026,SALARY,,500.00\n"
        statement_jobs.read_for(7, data, "a.csv")
        self.assertEqual(self.saved, [])
        statement_jobs.read_for(7, data, "a.csv", columns={"date": 0, "desc": 1, "debit": 2, "credit": 3})
        self.assertEqual((self.saved[0][0], json.loads(self.saved[0][2])["debit"]), (7, 2))

    def test_stats_put_the_worst_bank_first(self):
        rows = [{"bank": "SBI", "kind": "pdf", "outcome": "matched", "n": 9}, {"bank": "SBI", "kind": "pdf", "outcome": "check", "n": 1},
                {"bank": "Axis Bank", "kind": "pdf", "outcome": "none", "n": 3}, {"bank": "Axis Bank", "kind": "pdf", "outcome": "matched", "n": 1}]
        with mock.patch("backend.db.execute", return_value=rows):
            stats = statement_jobs.reading_stats()
        self.assertEqual([(s["bank"], s["total"], s["problem_pct"]) for s in stats], [("Axis Bank", 4, 75), ("SBI", 10, 10)])


class JobsTests(unittest.TestCase):
    def test_mode(self):
        for value, mode in (("", "inline"), ("separate", "separate"), ("Separate ", "separate"), ("nonsense", "inline")):
            with mock.patch.dict("os.environ", {"FIN_AI_JOBS": value}):
                self.assertEqual(jobs.mode(), mode)

    def test_the_jobs_program_never_loads_the_ai_model(self):
        import subprocess
        import sys
        code = ("import sys; from backend import no_real_db, jobs, extras, push, statement_jobs, security, sessions; "
                "print('torch' in sys.modules, 'backend.main' in sys.modules)")
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
        self.assertEqual(out.stdout.split(), ["False", "False"], out.stderr[-500:])


if __name__ == "__main__":
    unittest.main()
