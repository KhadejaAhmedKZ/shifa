"""Security plan item 28: typed input everywhere, parameterised queries only."""
import os
import re
import tempfile
import typing
import unittest
from pathlib import Path

_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_db.name}")
os.environ.setdefault("SEED_ON_START", "false")

from fastapi.routing import APIRoute  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from backend.database import init_db  # noqa: E402
from backend.main import app  # noqa: E402

init_db()

BACKEND = Path(__file__).resolve().parents[1]
client = TestClient(app, base_url="https://testserver")


def _bounded(field) -> bool:
    return any(getattr(m, "max_length", None) or getattr(m, "pattern", None) for m in field.metadata)


def _walk(model, seen, problems):
    if model in seen:
        return
    seen.add(model)
    for name, f in model.model_fields.items():
        ann = f.annotation
        args = typing.get_args(ann) or (ann,)
        where = f"{model.__name__}.{name}"
        if ann in (dict, typing.Any) or typing.get_origin(ann) is dict:
            problems.append(f"{where} is an untyped dict")
        is_text = ann is str or (typing.get_origin(ann) in (typing.Union, getattr(__import__("types"), "UnionType", None))
                                 and str in args)
        if is_text and not _bounded(f):
            problems.append(f"{where} has no max length")
        if typing.get_origin(ann) is list and not _bounded(f):
            problems.append(f"{where} list has no max length")
        for a in args:
            for b in (a, *typing.get_args(a)):
                if isinstance(b, type) and issubclass(b, BaseModel):
                    _walk(b, seen, problems)


class TypedInput(unittest.TestCase):
    def test_every_route_input_is_typed_and_bounded(self):
        problems, seen = [], set()
        for r in app.routes:
            if not isinstance(r, APIRoute):
                continue
            d = r.dependant
            for p in d.body_params + d.query_params + d.path_params + d.header_params + d.cookie_params:
                t = p.field_info.annotation
                if isinstance(t, type) and issubclass(t, BaseModel):
                    _walk(t, seen, problems)
                elif t in (dict, typing.Any, None):
                    problems.append(f"{r.path} {p.name} is untyped")
                elif t is str and not _bounded(p.field_info) and p in d.body_params + d.query_params:
                    problems.append(f"{r.path} {p.name} has no max length")
        self.assertEqual(problems, [])

    def test_wrong_types_rejected_before_any_code_runs(self):
        for body in ({"email": "not-an-email", "password": "x"}, {"email": ["a"], "password": 5}, "just a string"):
            r = client.post("/patients/login", json=body)
            self.assertEqual(r.status_code, 422, body)

    def test_too_long_text_rejected(self):
        r = client.post("/patients/register", json={"name": "x" * 500, "email": "long@example.com",
                                                     "password": "a long quiet afternoon", "consent": True})
        self.assertEqual(r.status_code, 422)


class ParameterisedQueries(unittest.TestCase):
    SQL_BUILT_FROM_STRINGS = re.compile(
        r"""(text|exec_driver_sql)\(\s*f["']|\.execute\(\s*f["']|["']\s*(SELECT|UPDATE|DELETE|INSERT)\b[^"']*["']\s*(%|\+|\.format)""",
        re.I)

    def test_no_sql_built_from_strings(self):
        found = []
        for path in BACKEND.rglob("*.py"):
            if "tests" in path.parts or path.name == "migrations.py":
                continue
            for i, line in enumerate(path.read_text().splitlines(), 1):
                if self.SQL_BUILT_FROM_STRINGS.search(line):
                    found.append(f"{path.relative_to(BACKEND)}:{i}")
        self.assertEqual(found, [])

    def test_migration_refuses_odd_identifiers(self):
        from backend import migrations

        self.assertTrue(migrations._IDENT.fullmatch("medications"))
        self.assertIsNone(migrations._IDENT.fullmatch('x"; DROP TABLE users; --'))

    def test_injection_text_is_just_data(self):
        r = client.post("/patients/login", json={"email": "a@example.com", "password": "' OR '1'='1"})
        self.assertEqual(r.status_code, 401)


if __name__ == "__main__":
    unittest.main()
