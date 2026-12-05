"""Tests for linked publications of the same obligation. Run: python -m unittest discover -s coletor -v"""
import csv
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect  # noqa: E402
import repeticoes  # noqa: E402

GROUPS = repeticoes.load_groups()
SME_REF, SME_COPY = "46392114000125-2-001006/2026", "46392114000125-2-000587/2024"
PF_A, PF_B = "49269244000163-2-000911/2024", "49269244000163-2-000913/2024"


CHECKED = {m: f for g in GROUPS for m, f in g["conferido"].items()}


def checked(ident, **kw):
    """A record as it was when the group was checked by hand."""
    return {"id": ident, **CHECKED[ident], **kw}


def rec(ident, **kw):
    base = {"id": ident, "orgao_cnpj": ident[:14], "numero": "00038", "cnpj": "12183911000180",
            "valor_global": 100.0, "assinatura": "2026-03-26", "publicacao": "2026-03-30"}
    return {**base, **kw}


class TableTests(unittest.TestCase):
    def test_reviewed_table_is_consistent(self):
        self.assertEqual(repeticoes.check(GROUPS), [])
        status = {g["grupo"]: g["situacao"] for g in GROUPS}
        self.assertEqual(status, {"PR-0001": "confirmada", "PR-0002": "confirmada", "PR-0003": "inconclusiva",
                                  "PR-0004": "inconclusiva", "PR-0005": "inconclusiva", "PR-0006": "descartada",
                                  "PR-0007": "inconclusiva"})
        # The reference record is chosen by consistency, not recency: the 2026 contract keeps the 2026 id.
        self.assertEqual(next(g for g in GROUPS if g["grupo"] == "PR-0001")["canonico"], SME_REF)

    def test_check_rejects_bad_groups(self):
        bad = [{"grupo": "X", "situacao": "confirmada", "registros": ["a", "b"], "canonico": "c", "validacao": "v"},
               {"grupo": "Y", "situacao": "inconclusiva", "registros": ["b", "d"], "canonico": "b", "validacao": ""}]
        problems = " | ".join(repeticoes.check(bad))
        for text in ("sem registro de referência", "só grupo confirmado", "sem referência à validação",
                     "mais de um grupo"):
            self.assertIn(text, problems)


class ApplyTests(unittest.TestCase):
    def test_only_confirmed_copies_leave_the_sums(self):
        records = [checked(SME_REF), checked(SME_COPY), checked("13864377000130-2-000281/2026"),
                   checked("13864377000130-2-000285/2026"), checked(PF_A), checked(PF_B)]
        out = repeticoes.apply(records, GROUPS)
        by = {r["id"]: r for r in records}
        self.assertEqual(by[SME_COPY]["repeticao"], {"grupo": "PR-0001", "situacao": "confirmada",
                                                     "canonico": SME_REF, "validacao": GROUPS[0]["validacao"]})
        self.assertEqual(by["13864377000130-2-000285/2026"]["repeticao"]["situacao"], "inconclusiva")
        self.assertNotIn("canonico", by["13864377000130-2-000285/2026"]["repeticao"])
        self.assertEqual(by[PF_B]["repeticao"]["situacao"], "descartada")
        self.assertEqual((out["registros_fora_da_soma"], out["valor_fora_da_soma"]), (1, 1658243.6))
        self.assertIn("49269244000163-2-000131/2026", out["registros_ausentes"])
        # Applying again starts from scratch (no stale tags).
        repeticoes.apply(records, [])
        self.assertFalse(any("repeticao" in r for r in records))


class CandidateTests(unittest.TestCase):
    def test_natural_persons_are_never_keyed(self):
        # Regression (pair PR-0006): two different people, same typed number, value and date. The public
        # record hides who they are, so the anonymized supplier must not make them look like one contract.
        a = rec("49269244000163-2-000911/2024", cnpj=None, numero="107526460", valor_global=6000.0)
        b = rec("49269244000163-2-000913/2024", cnpj=None, numero="107526460", valor_global=6000.0)
        self.assertEqual(repeticoes.candidates([a, b], []), [])

    def test_companies_with_same_number_and_value_are_candidates_until_reviewed(self):
        a, b = rec("13864377000130-2-000281/2026"), rec("13864377000130-2-000285/2026", numero=" 00038")
        self.assertEqual(repeticoes.candidates([a, b], []), [[a["id"], b["id"]]])
        self.assertEqual(repeticoes.candidates([a, b], GROUPS), [])
        self.assertEqual(repeticoes.candidates([a, rec("13864377000130-2-000286/2026", valor_global=99.0)], []), [])


class OutputTests(unittest.TestCase):
    def test_outputs_keep_every_record_and_tag_the_group(self):
        sample = collect.build_from_sample(json.loads(collect.SAMPLE_FILE.read_text(encoding="utf-8")))[0]
        recs = [dict(sample, **checked(SME_REF)), dict(sample, **checked(SME_COPY))]
        with tempfile.TemporaryDirectory() as d:
            meta = collect.write_outputs(Path(d), recs, {}, "pncp", {}, collect.DEFAULT_SITE_URL, [])
            data = json.loads((Path(d) / "contratos.json").read_text(encoding="utf-8"))
            self.assertEqual(sorted(r["id"] for r in data["registros"]), sorted([SME_REF, SME_COPY]))
            self.assertEqual(meta["publicacoes_repetidas"]["registros_fora_da_soma"], 1)
            sheet = {row["id"]: row for row in csv.DictReader(
                io.StringIO((Path(d) / "contratos.csv").read_text(encoding="utf-8-sig")), delimiter=";")}
            self.assertEqual((sheet[SME_COPY]["repeticao_grupo"], sheet[SME_COPY]["repeticao_canonico"],
                              sheet[SME_COPY]["repeticao_soma"], sheet[SME_REF]["repeticao_soma"]),
                             ("PR-0001", SME_REF, "nao", "sim"))


class GuardTests(unittest.TestCase):
    def test_a_changed_decision_field_reopens_the_group(self):
        records = [checked(SME_REF), checked(SME_COPY, valor_global=1700000.0)]
        out = repeticoes.apply(records, GROUPS)
        self.assertEqual(out["registros_fora_da_soma"], 0)  # no financial effect until a new review
        self.assertEqual(out["em_revisao"], [{"grupo": "PR-0001", "situacao_conferida": "confirmada",
                                              "alteracoes": {SME_COPY: ["valor_global"]}}])
        self.assertEqual(records[1]["repeticao"]["situacao"], "em_revisao")
        self.assertNotIn("canonico", records[1]["repeticao"])

    def test_new_files_or_amendments_do_not_reopen_it(self):
        records = [checked(SME_REF), checked(SME_COPY, arquivos=[{"titulo": "novo"}], termos=[{"tipo": "aditivo"}],
                                              objeto="texto corrigido", detalhes_em="2026-12-05")]
        out = repeticoes.apply(records, GROUPS)
        self.assertEqual((out["em_revisao"], out["registros_fora_da_soma"]), ([], 1))


if __name__ == "__main__":
    unittest.main()
