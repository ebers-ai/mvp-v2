"""Testes pra pipe/terminology_mapper/agent/tools.py.

_primary_term e is_vector_search_configured são lógica pura (só stdlib) e
rodam em qualquer shell - tools.py importa numpy/psycopg2/sentence_transformers
só dentro do corpo de search_snomed (lazy), então o módulo em si carrega sem
esses pacotes instalados (confirmado nesta sandbox, onde nenhum dos três está
disponível). O caminho de rede/DB de search_snomed é exercitado aqui via
unittest.mock, injetando módulos falsos em sys.modules - não testa a query
SQL contra um Postgres real, só a lógica de composição do resultado
(cache do modelo, parsing de term_concat, shape do candidato devolvido)."""

from __future__ import annotations

import os
import sys
import types
import unittest
from unittest.mock import MagicMock, patch

from pipe.terminology_mapper.agent.tools import _primary_term, is_vector_search_configured


class PrimaryTermTests(unittest.TestCase):
    def test_extracts_first_segment_of_multi_term_concat(self):
        term_concat = "Pneumonia (disorder). Pneumonitis. Lung infection"
        self.assertEqual(_primary_term(term_concat), "Pneumonia (disorder)")

    def test_single_term_returned_as_is(self):
        self.assertEqual(_primary_term("Hypertension (disorder)"), "Hypertension (disorder)")

    def test_empty_string_returns_empty(self):
        self.assertEqual(_primary_term(""), "")

    def test_strips_surrounding_whitespace(self):
        self.assertEqual(_primary_term("  Fever (finding).  Pyrexia"), "Fever (finding).  Pyrexia".split(". ")[0].strip())


class VectorSearchConfiguredTests(unittest.TestCase):
    def setUp(self):
        self._env_backup = dict(os.environ)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._env_backup)

    def _set(self, **values):
        for key in ("SNOMED_VECTOR_DB", "DATABASE_URL_VECTOR"):
            os.environ.pop(key, None)
        for key, value in values.items():
            os.environ[key] = value

    def test_disabled_flag_is_not_configured_even_with_url(self):
        self._set(SNOMED_VECTOR_DB="false", DATABASE_URL_VECTOR="postgresql://x")
        self.assertFalse(is_vector_search_configured())

    def test_enabled_flag_without_url_is_not_configured(self):
        self._set(SNOMED_VECTOR_DB="true")
        self.assertFalse(is_vector_search_configured())

    def test_enabled_flag_with_url_is_configured(self):
        self._set(SNOMED_VECTOR_DB="true", DATABASE_URL_VECTOR="postgresql://x")
        self.assertTrue(is_vector_search_configured())

    def test_accepts_common_truthy_string_variants(self):
        for value in ("1", "true", "TRUE", "yes", "on"):
            self._set(SNOMED_VECTOR_DB=value, DATABASE_URL_VECTOR="postgresql://x")
            self.assertTrue(is_vector_search_configured(), f"expected {value!r} to be truthy")

    def test_missing_flag_defaults_to_not_configured(self):
        self._set(DATABASE_URL_VECTOR="postgresql://x")
        self.assertFalse(is_vector_search_configured())

    def test_blank_url_is_not_configured(self):
        self._set(SNOMED_VECTOR_DB="true", DATABASE_URL_VECTOR="   ")
        self.assertFalse(is_vector_search_configured())


class SearchSnomedMockedIntegrationTests(unittest.TestCase):
    """Mocka numpy/psycopg2/sentence_transformers pra exercitar o corpo de
    search_snomed sem precisar desses pacotes instalados nem de um Postgres
    real - cobre a composição do resultado (cache do modelo, distance,
    term_concat -> term), não a query SQL em si."""

    def setUp(self):
        self._env_backup = dict(os.environ)
        os.environ["SNOMED_VECTOR_DB"] = "true"
        os.environ["DATABASE_URL_VECTOR"] = "postgresql://example"

        self.fake_numpy = types.ModuleType("numpy")
        fake_array = MagicMock()
        fake_array.astype.return_value = fake_array
        fake_array.__getitem__.return_value = fake_array
        fake_array.tolist.return_value = [0.1, 0.2, 0.3]
        self.fake_numpy.float32 = "float32"

        self.fake_model_instance = MagicMock()
        self.fake_model_instance.encode.return_value = fake_array

        self.fake_st_module = types.ModuleType("sentence_transformers")
        self.fake_st_module.SentenceTransformer = MagicMock(return_value=self.fake_model_instance)

        self.fake_cursor = MagicMock()
        self.fake_cursor.fetchall.return_value = [(38341003, "Hypertension (disorder). High blood pressure", 0.0421)]
        fake_conn = MagicMock()
        fake_conn.cursor.return_value = self.fake_cursor

        self.fake_psycopg2 = types.ModuleType("psycopg2")
        self.fake_psycopg2.connect = MagicMock(return_value=fake_conn)
        fake_sql_module = types.ModuleType("psycopg2.sql")
        fake_sql_module.SQL = lambda text: types.SimpleNamespace(format=lambda **kw: text)
        fake_sql_module.Identifier = lambda name: name
        self.fake_psycopg2.sql = fake_sql_module

        self._modules_patch = patch.dict(
            sys.modules,
            {
                "numpy": self.fake_numpy,
                "sentence_transformers": self.fake_st_module,
                "psycopg2": self.fake_psycopg2,
                "psycopg2.sql": fake_sql_module,
            },
        )
        self._modules_patch.start()

        import pipe.terminology_mapper.agent.tools as tools_module

        tools_module._ST_MODEL = None
        self.tools_module = tools_module

    def tearDown(self):
        self._modules_patch.stop()
        os.environ.clear()
        os.environ.update(self._env_backup)
        self.tools_module._ST_MODEL = None

    def test_search_returns_candidate_shaped_with_term_and_distance(self):
        results = self.tools_module.search_snomed("hipertensão")
        self.assertEqual(len(results), 1)
        candidate = results[0]
        self.assertEqual(candidate["conceptId"], 38341003)
        self.assertEqual(candidate["term"], "Hypertension (disorder)")
        self.assertEqual(candidate["matched_term"], "Hypertension (disorder). High blood pressure")
        self.assertAlmostEqual(candidate["distance"], 0.0421)

    def test_model_is_instantiated_once_across_multiple_calls(self):
        self.tools_module.search_snomed("hipertensão")
        self.tools_module.search_snomed("diabetes")
        self.assertEqual(self.fake_st_module.SentenceTransformer.call_count, 1)

    def test_disabled_search_never_touches_network_modules(self):
        os.environ["SNOMED_VECTOR_DB"] = "false"
        results = self.tools_module.search_snomed("hipertensão")
        self.assertEqual(results, [])
        self.fake_psycopg2.connect.assert_not_called()


if __name__ == "__main__":
    unittest.main()
