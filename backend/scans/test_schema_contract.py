"""B's models must keep matching the team's reference schema (docs/db/schema.sql).

Compares column names, NULL-ability, type family / VARCHAR length and UQ_/CK_ constraint names for the
tables B owns. Fails with a readable diff when a model drifts from the schema (or the schema changes).
"""
import re
from pathlib import Path

from django.apps import apps
from django.db import models
from django.test import SimpleTestCase

SCHEMA = Path(__file__).resolve().parents[2] / 'docs' / 'db' / 'schema.sql'
B_TABLES = ['projects', 'project_versions', 'project_pages', 'scans', 'issues', 'issue_elements', 'issue_suggestions']


def parse_schema(text: str) -> dict:
    tables = {}
    for name, body in re.findall(r'CREATE TABLE `(\w+)` \((.*?)\n\) ENGINE', text, re.S):
        cols, constraints = {}, set()
        for line in body.splitlines():
            line = re.sub(r" COMMENT '.*'", '', line.strip().rstrip(','))
            m = re.match(r'`(\w+)` ([A-Z]+(?:\(\d+\))?)(.*)', line)
            if m:
                cols[m[1]] = (m[2], 'NOT NULL' not in m[3] and 'AUTO_INCREMENT' not in m[3])
            c = re.match(r'CONSTRAINT `((?:UQ|CK)_\w+)`', line)
            if c:
                constraints.add(c[1])
        tables[name] = (cols, constraints)
    return tables


def model_column(field) -> tuple[str, bool]:
    if isinstance(field, models.ForeignKey):
        field = field.target_field
    if isinstance(field, (models.BigAutoField, models.BigIntegerField)):
        sql = 'BIGINT'
    elif isinstance(field, models.IntegerField):
        sql = 'INT'
    elif isinstance(field, models.CharField):
        sql = f'VARCHAR({field.max_length})'
    elif isinstance(field, models.TextField):
        sql = 'TEXT'
    elif isinstance(field, models.DateTimeField):
        sql = 'DATETIME'
    elif isinstance(field, models.JSONField):
        sql = 'JSON'
    else:
        sql = type(field).__name__
    return sql


class SchemaContractTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not SCHEMA.exists():
            raise cls.skipTest(cls, f'{SCHEMA} not found')
        cls.schema = parse_schema(SCHEMA.read_text(encoding='utf-8'))
        cls.models = {m._meta.db_table: m for m in apps.get_models() if m._meta.db_table in B_TABLES}

    def test_all_b_tables_exist_in_both(self):
        self.assertEqual(sorted(self.models), sorted(B_TABLES))
        self.assertTrue(set(B_TABLES) <= set(self.schema))

    def test_columns_match(self):
        for table in B_TABLES:
            with self.subTest(table=table):
                schema_cols, _ = self.schema[table]
                fields = {f.column: f for f in self.models[table]._meta.concrete_fields}
                self.assertEqual(sorted(fields), sorted(schema_cols), 'column names differ')
                for col, (sql_type, nullable) in schema_cols.items():
                    f = fields[col]
                    self.assertEqual(model_column(f), sql_type, f'{table}.{col} type')
                    self.assertEqual(f.null, nullable, f'{table}.{col} NULL-ability')

    def test_constraint_names_match(self):
        for table in B_TABLES:
            with self.subTest(table=table):
                _, schema_constraints = self.schema[table]
                meta = {c.name for c in self.models[table]._meta.constraints}
                self.assertEqual(meta, schema_constraints)

    def test_primary_keys_match(self):
        for table in B_TABLES:
            with self.subTest(table=table):
                pk_col = self.models[table]._meta.pk.column
                self.assertEqual(pk_col, {'projects': 'project_id', 'project_versions': 'version_id', 'project_pages': 'page_id',
                                          'scans': 'scan_id', 'issues': 'issue_id', 'issue_elements': 'element_id',
                                          'issue_suggestions': 'suggestion_id'}[table])
