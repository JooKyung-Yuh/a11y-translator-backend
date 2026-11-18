"""C's models must keep matching the team's reference schema (docs/db/schema.sql), like scans.test_schema_contract for B.

Compares column names, NULL-ability, type family / VARCHAR length, primary key columns and UQ_/CK_ constraint names.
"""
import re
from pathlib import Path

from django.apps import apps
from django.db import models
from django.test import SimpleTestCase

SCHEMA = Path(__file__).resolve().parents[2] / 'docs' / 'db' / 'schema.sql'
C_TABLES = {  # table -> primary key column(s)
    'tasks': ['task_id'],
    'task_assignments': ['assignment_id'],
    'task_transfer_requests': ['request_id'],
    'role_rules': ['category'],
    'comments': ['comment_id'],
    'comment_mentions': ['comment_id', 'mentioned_user_id'],
}


def parse_schema(text: str) -> dict:
    """{table: (columns {name: (sql_type, nullable)}, constraint names, primary key columns)}"""
    tables = {}
    for name, body in re.findall(r'CREATE TABLE `(\w+)` \((.*?)\n\) ENGINE', text, re.S):
        cols, constraints, pk = {}, set(), []
        for line in body.splitlines():
            line = re.sub(r" COMMENT '.*'", '', line.strip().rstrip(','))
            m = re.match(r'`(\w+)` ([A-Z]+(?:\(\d+\))?)(.*)', line)
            if m:
                cols[m[1]] = (m[2], 'NOT NULL' not in m[3] and 'AUTO_INCREMENT' not in m[3])
            c = re.match(r'CONSTRAINT `((?:UQ|CK)_\w+)`', line)
            if c:
                constraints.add(c[1])
            p = re.match(r'PRIMARY KEY \((.*?)\)', line)
            if p:
                pk = re.findall(r'`(\w+)`', p[1])
        tables[name] = (cols, constraints, pk)
    return tables


def sql_type(field) -> str:
    if isinstance(field, models.ForeignKey):
        field = field.target_field
    for cls, sql in ((models.BigAutoField, 'BIGINT'), (models.BigIntegerField, 'BIGINT'), (models.IntegerField, 'INT'),
                     (models.TextField, 'TEXT'), (models.DateTimeField, 'DATETIME'), (models.DateField, 'DATE'),
                     (models.BooleanField, 'BOOLEAN'), (models.JSONField, 'JSON')):
        if isinstance(field, cls):
            return sql
    if isinstance(field, models.CharField):
        return f'VARCHAR({field.max_length})'
    return type(field).__name__


class SchemaContractTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not SCHEMA.exists():
            raise cls.skipTest(cls, f'{SCHEMA} not found')
        cls.schema = parse_schema(SCHEMA.read_text(encoding='utf-8'))
        cls.models = {m._meta.db_table: m for m in apps.get_models() if m._meta.db_table in C_TABLES}

    def columns(self, table):
        return {f.column: f for f in self.models[table]._meta.concrete_fields if f.column}

    def test_all_c_tables_exist_in_both(self):
        self.assertEqual(sorted(self.models), sorted(C_TABLES))
        self.assertTrue(set(C_TABLES) <= set(self.schema))

    def test_columns_match(self):
        for table in C_TABLES:
            with self.subTest(table=table):
                schema_cols, _, _ = self.schema[table]
                fields = self.columns(table)
                self.assertEqual(sorted(fields), sorted(schema_cols), 'column names differ')
                for col, (expected, nullable) in schema_cols.items():
                    self.assertEqual(sql_type(fields[col]), expected, f'{table}.{col} type')
                    self.assertEqual(fields[col].null, nullable, f'{table}.{col} NULL-ability')

    def test_constraint_names_match(self):
        for table in C_TABLES:
            with self.subTest(table=table):
                _, schema_constraints, _ = self.schema[table]
                self.assertEqual({c.name for c in self.models[table]._meta.constraints}, schema_constraints)

    def test_primary_keys_match(self):
        for table, pk in C_TABLES.items():
            with self.subTest(table=table):
                self.assertEqual(self.schema[table][2], pk)
                meta_pk = self.models[table]._meta.pk
                cols = [f.column for f in getattr(meta_pk, 'fields', [meta_pk])]
                self.assertEqual(cols, pk)
