"""Offline startup diagnostics: no DB URL, network or real credentials required."""
import ast
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from store import Store, schema_startup_detail


class ProgrammingError(Exception):
    sqlstate = None


class FakeConnection:
    def __init__(self, fail_when=None, commit_error=False):
        self.fail_when = fail_when
        self.commit_error = commit_error

    def execute(self, sql, params=()):
        if self.fail_when and self.fail_when(sql):
            raise ProgrammingError("PRIVATE_TEST_VALUE_NOT_FOR_LOGS")
        return types.SimpleNamespace(rowcount=1)

    def commit(self):
        if self.commit_error:
            raise ProgrammingError("PRIVATE_TEST_VALUE_NOT_FOR_LOGS")

    def rollback(self):
        pass

    def close(self):
        pass


def fake_psycopg(connect):
    module = types.ModuleType("psycopg")
    module.connect = connect
    rows = types.ModuleType("psycopg.rows")
    rows.dict_row = object()
    return {"psycopg": module, "psycopg.rows": rows}


def startup_detail(connect):
    with patch.dict(sys.modules, fake_psycopg(connect)):
        try:
            Store(url="synthetic-no-network").init("demo", "Demo")
        except ProgrammingError as exc:
            return schema_startup_detail(exc)
    raise AssertionError("Expected synthetic failure")


class StartupDiagnostics(unittest.TestCase):
    def test_connection_failure_is_distinct(self):
        def connect(*a, **kw):
            raise ProgrammingError("PRIVATE_TEST_VALUE_NOT_FOR_LOGS")
        self.assertEqual(startup_detail(connect), ("postgres_connect", "none"))

    def test_search_path_and_schema_creation_are_distinct(self):
        for prefix, expected in [
            ("SET search_path", "set_search_path"),
            ("CREATE SCHEMA", "create_schema"),
        ]:
            with self.subTest(prefix=prefix):
                self.assertEqual(startup_detail(lambda *a, **kw: FakeConnection(
                    lambda sql: sql.startswith(prefix))), (expected, "none"))

    def test_schema_statement_ordinal_and_insert(self):
        self.assertEqual(startup_detail(lambda *a, **kw: FakeConnection(
            lambda sql: sql.strip().startswith("CREATE TABLE IF NOT EXISTS restaurants"))),
            ("execute_schema_statement", "1"))
        self.assertEqual(startup_detail(lambda *a, **kw: FakeConnection(
            lambda sql: sql.startswith("INSERT INTO restaurants"))),
            ("insert_restaurant", "none"))

    def test_commit_error(self):
        self.assertEqual(startup_detail(lambda *a, **kw: FakeConnection(commit_error=True)),
                         ("transaction_commit", "none"))

    def test_existing_sqlite_init_and_idempotency(self):
        with tempfile.TemporaryDirectory() as temp:
            db = Store(path=str(Path(temp) / "demo.db"))
            db.init("demo", "Demo", True)
            db.init("demo", "Demo", True)
            self.assertEqual(len(db.tables("demo")), 6)
            self.assertEqual(len(db.menu("demo")), 8)

    def test_classification_omits_sensitive_exception_message(self):
        # Load only the pure classifier, not the Streamlit application.
        tree = ast.parse((Path(__file__).resolve().parents[1] / "app.py").read_text())
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                  and n.name == "database_error_hint")
        scope = {}
        exec(compile(ast.Module(body=[fn], type_ignores=[]), "<classifier>", "exec"), scope)
        classify = scope["database_error_hint"]
        for message, operation, code in [
            ("PRIVATE_TEST_VALUE_NOT_FOR_LOGS", "postgres_connect", "DB14"),
            ("the query has 0 placeholders but 1 parameters were passed PRIVATE_TEST_VALUE_NOT_FOR_LOGS",
             "insert_restaurant", "DB15"),
            ("PRIVATE_TEST_VALUE_NOT_FOR_LOGS", "execute_schema_statement", "DB16"),
        ]:
            hint = classify(ProgrammingError(message), operation)
            self.assertTrue(hint.startswith(code))
            self.assertNotIn("PRIVATE_TEST_VALUE_NOT_FOR_LOGS", hint)


if __name__ == "__main__":
    unittest.main()
