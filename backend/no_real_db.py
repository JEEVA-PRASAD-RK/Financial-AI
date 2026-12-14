"""Imported first by every unit test: keeps the tests away from the real database.

Some code under test writes small records (sign-ins, feature use) without the
test noticing. With the name below those writes have nowhere to go, instead of
landing in the database that backend/.env points at.
"""
import os

os.environ["FIN_AI_DB_NAME"] = "finace_unit_tests_have_no_database"
