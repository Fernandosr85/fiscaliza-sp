"""Tests for the purchasing-unit attribution. Run: python -m unittest discover -s coletor -v"""
import csv
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import atribuicao  # noqa: E402
import collect  # noqa: E402

ORGS = json.loads(collect.ORGAOS_FILE.read_text(encoding="utf-8"))
DOC = json.loads(atribuicao.UNITS_FILE.read_text(encoding="utf-8"))
TABLE = atribuicao.load_table()
BUTANTA = "05546795000151"
MBOI = "05510098000140"
MOOCA = "05611299000134"
SMSUB = "49269236000117"
SME = "46392114000125"
SAUDE = "13864377000130"


def by_name(fragment):
    hits = [c for c, o in ORGS.items() if o["nome"] == fragment]
    assert len(hits) == 1, fragment
    return hits[0]


class NormalizeTests(unittest.TestCase):
    def test_accents_case_spacing_and_separators(self):
        self.assertEqual(atribuicao.normalize_unit("PMSP- Secretaria  Municipal das Subprefeituras"),
                         "PMSP - SECRETARIA MUNICIPAL DAS SUBPREFEITURAS")
        self.assertEqual(atribuicao.normalize_unit("PMSP - SUBPREFEITURA JAÇANÃ / TREMEMBÉ"),
                         "PMSP - SUBPREFEITURA JACANA/TREMEMBE")
        self.assertEqual(atribuicao.normalize_unit(None), "")


class TableTests(unittest.TestCase):
    def test_keys_are_normalized_and_targets_are_monitored_bodies(self):
        for unit, entry in DOC["unidades"].items():
            self.assertEqual(atribuicao.normalize_unit(unit), unit)
            self.assertIn(entry["orgao"], ORGS, unit)
            self.assertEqual(entry["nome"], ORGS[entry["orgao"]]["nome"], unit)

    def test_regional_boards_stay_with_their_department(self):
        boards = [u for u in TABLE if "DIRETORIA REG" in u]
        health = [u for u in TABLE if "SAUDE" in u and "COORD" in u]
        self.assertTrue(boards and health)
        self.assertEqual({TABLE[u] for u in boards}, {SME})  # e.g. the São Mateus board is not the subprefeitura
        self.assertEqual({TABLE[u] for u in health}, {SAUDE})

    def test_subprefeitura_units_map_to_subprefeituras(self):
        for unit, cnpj in TABLE.items():
            if "SUBPREFEITURA " in unit or "PREFEITURA REGIONAL " in unit:
                self.assertTrue(ORGS[cnpj]["nome"].startswith("Subprefeitura"), unit)
            if "SUBPREFEITURAS" in unit or "PREFEITURAS REGIONAIS" in unit:
                self.assertEqual(cnpj, SMSUB, unit)

    def test_units_published_under_the_butanta_cnpj(self):
        self.assertEqual(TABLE["PMSP - SUBPREFEITURA M'BOI MIRIM"], MBOI)
        self.assertEqual(TABLE["PMSP - SUBPREFEITURA MOOCA"], MOOCA)
        self.assertEqual(TABLE["PMSP - SECRETARIA MUNICIPAL DAS SUBPREFEITURAS"], SMSUB)
        self.assertEqual(TABLE["PMSP - SUBPREFEITURA PERUS"], by_name("Subprefeitura Perus/Anhanguera"))
        self.assertEqual(TABLE["PMSP - PREFEITURA REGIONAL CAMPO LIMPO"], by_name("Subprefeitura Campo Limpo"))


class AttributeTests(unittest.TestCase):
    def test_rules(self):
        table = {"PMSP - SUBPREFEITURA MOOCA": MOOCA, "UNIDADE DUPLA": None}
        rec = {"orgao_cnpj": BUTANTA, "unidade": "PMSP - Subprefeitura Mooca"}
        self.assertEqual(atribuicao.attribute(rec, table, ORGS), (MOOCA, "unidade"))
        self.assertEqual(atribuicao.attribute(dict(rec, unidade="Unidade nova"), table, ORGS), (BUTANTA, "cnpj"))
        self.assertEqual(atribuicao.attribute(dict(rec, unidade="Unidade dupla"), table, ORGS), (BUTANTA, "ambigua"))
        # A target outside the monitored list is never used.
        self.assertEqual(atribuicao.attribute(rec, {"PMSP - SUBPREFEITURA MOOCA": "00000000000191"}, ORGS),
                         (BUTANTA, "ambigua"))

    def test_apply_reports_units_without_rule(self):
        recs = [{"orgao_cnpj": BUTANTA, "unidade": "PMSP - SUBPREFEITURA MOOCA"},
                {"orgao_cnpj": BUTANTA, "unidade": "Unidade nova"}, {"orgao_cnpj": BUTANTA, "unidade": "Unidade nova"}]
        self.assertEqual(atribuicao.apply(recs, ORGS), {"Unidade nova": 2})
        self.assertEqual([r["orgao_atribuido"] for r in recs], [MOOCA, BUTANTA, BUTANTA])


class OutputTests(unittest.TestCase):
    def test_outputs_keep_the_publication_and_add_the_attribution(self):
        base = collect.build_from_sample(json.loads(collect.SAMPLE_FILE.read_text(encoding="utf-8")))[0]
        rec = dict(base, id=f"{BUTANTA}-2-000001/2026", orgao_cnpj=BUTANTA, unidade="PMSP - SUBPREFEITURA MOOCA")
        orgs = {BUTANTA: ORGS[BUTANTA], MOOCA: ORGS[MOOCA]}
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            meta = collect.write_outputs(out, [rec], orgs, "pncp", {"inicio": "2021-01-01", "fim": "2026-12-04"},
                                         collect.DEFAULT_SITE_URL, [])
            row = json.loads((out / "contratos.json").read_text(encoding="utf-8"))["registros"][0]
            self.assertEqual((row["id"], row["orgao_cnpj"]), (rec["id"], BUTANTA))
            self.assertEqual((row["orgao_atribuido"], row["atribuicao"]), (MOOCA, "unidade"))
            self.assertEqual(meta["contratos_por_orgao"], {BUTANTA: 1})
            self.assertEqual(meta["contratos_por_orgao_atribuido"], {MOOCA: 1})
            self.assertEqual(meta["atribuicao"], {"unidade": 1})
            self.assertEqual(meta["unidades_sem_regra"], {})
            sheet = list(csv.DictReader(io.StringIO((out / "contratos.csv").read_text(encoding="utf-8-sig")),
                                        delimiter=";"))
            self.assertEqual((sheet[0]["orgao_cnpj"], sheet[0]["orgao_atribuido"], sheet[0]["orgao_atribuido_nome"]),
                             (BUTANTA, MOOCA, "Subprefeitura Mooca"))
            self.assertIn(rec["id"], (out / "rss" / f"{MOOCA}.xml").read_text(encoding="utf-8"))
            self.assertNotIn(rec["id"], (out / "rss" / f"{BUTANTA}.xml").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
