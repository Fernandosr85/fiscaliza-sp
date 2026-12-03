import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import revisao_relacoes as rr  # noqa: E402

ROW = {"id": "x", "orgao": "SECRETARIA MUNICIPAL DE EDUCACAO", "numero_contrato_pncp": "00205",
       "processo": "6016.2026/0037169-0", "valor_global": "55.000,00",
       "candidatos_sof": "cod 9417 | nº 205/SEM/2026 | Secretaria Municipal de Educação | principal 55.000,00 | empenhado líq. 55.000,00",
       "codigo_sof_correto": "pendente_sem_documento", "evidencia_url": "", "evidencia_descricao": "", "observacao": "",
       "revisor": "", "data_revisao": ""}


def sheet(rows, doc_id="SME-2026"):
    text = "\n".join(f"[linha {i}] " + " | ".join(r) for i, r in enumerate(rows, 2))
    return {"id": doc_id, "url": "https://example.gov.br/c.xlsx", "titulo": "Contratos 2026 - SME",
            "paginas": [{"n": 1, "metodo": "planilha", "aba": "Plan1", "texto": text}]}


class ListReviewTests(unittest.TestCase):
    def test_number_process_and_value_in_one_row_sustain_the_code(self):
        doc = sheet([["205/SME/2026", "6016.2026/0037169-0", "EMPRESA X", "55000"]])
        res = rr.review_row(ROW, [doc])
        self.assertEqual((res["proposta"], res["nivel"]), ("9417", "sustentado_relacao"))
        self.assertIn("aba Plan1, linha 2", rr.describe(res))  # SOF typo 'SEM' tolerated through the agency acronym

    def test_value_or_process_missing_gives_indeterminate_not_a_code(self):
        other_value = sheet([["205/SME/2026", "6016.2026/0037169-0", "60000"]])
        self.assertEqual(rr.review_row(ROW, [other_value])["nivel"], "relacao_divergente")
        other_process = sheet([["205/SME/2026", "6016.2026/0099999-1", "55.000,00"]])
        self.assertEqual(rr.review_row(ROW, [other_process])["proposta"], "indeterminado")

    def test_split_cells_do_not_join_into_a_number_and_other_years_do_not_count(self):
        wrong_year = sheet([["205/SME/2025", "6016.2026/0037169-0", "55000"]])
        self.assertEqual(rr.review_row(ROW, [wrong_year])["proposta"], "pendente_sem_documento")

    def test_only_the_rows_own_agency_lists_are_searched(self):
        doc = sheet([["205/SME/2026", "6016.2026/0037169-0", "55000"]], doc_id="SMC-2026")
        self.assertEqual(rr.review_row(ROW, [doc])["nivel"], "sem_relacao")

    def test_two_candidates_matching_give_indeterminate(self):
        row = dict(ROW, candidatos_sof=ROW["candidatos_sof"] + " || cod 9500 | nº 205/SME/2026 | x | principal 55.000,00 | e")
        doc = sheet([["205/SME/2026", "6016.2026/0037169-0", "55000"]])
        self.assertEqual(rr.review_row(row, [doc])["nivel"], "relacao_ambigua")

    def test_pdf_list_records_are_split_by_process(self):
        text = ("Processo 6016.2026/0011111-1 Termo de contrato 204/SME/2026 valor R$ 55.000,00\n"
                "Processo 6016.2026/0037169-0 Termo de contrato 205/SME/2026 valor R$ 55.000,00")
        doc = {"id": "SME-2026-PDF", "url": "https://example.gov.br/c.pdf", "titulo": "Relação",
               "paginas": [{"n": 3, "metodo": "texto", "texto": text}]}
        res = rr.review_row(ROW, [doc])
        self.assertEqual(res["proposta"], "9417")
        self.assertIn("p. 3, registro 2", rr.describe(res))

    def test_another_series_with_the_same_sequence_is_not_a_hit(self):
        row = dict(ROW, orgao="SECRETARIA MUNICIPAL DE CULTURA", numero_contrato_pncp="00044",
                   processo="6025.2026/0008405-3",
                   candidatos_sof="cod 25768 | nº 044/SMC-G/2026-A | Cultura | principal 290.000,00 | e")
        other = sheet([["00044-2026-PE", "6025.2026/0000388-6", "3500"]], doc_id="SMC-2026")
        self.assertEqual(rr.review_row(row, [other])["nivel"], "sem_relacao")
        own = sheet([["044/SMC-G/2026-A", "Prestação de serviços", "6025.2026/0008405-3", "290000"]], doc_id="SMC-2026")
        self.assertEqual(rr.review_row(row, [other, own])["proposta"], "25768")

    def test_cell_line_breaks_keep_the_row_together(self):
        doc = sheet([["205/SME/2026", "objeto longo"]])
        doc["paginas"][0]["texto"] += "\ncontinuação do objeto | 6016.2026/0037169-0 | 55000"
        self.assertEqual(rr.review_row(ROW, [doc])["proposta"], "9417")

    def test_amendment_row_citing_the_contract_is_accepted_and_flagged(self):
        doc = sheet([["TERMO DE ADITAMENTO Nº025/2026 AO TERMO DE CONTRATO Nº205/SME/2026", "6016.2026/0037169-0",
                      "ACRÉSCIMO", "4000"]])
        res = rr.review_row(ROW, [doc])
        self.assertEqual((res["proposta"], res["nivel"]), ("9417", "sustentado_relacao_aditamento"))
        self.assertIn("valor não conferido", rr.describe(res))
        own = sheet([["TERMO DE CONTRATO Nº 205/SME/COMPS/2026", "6016.2026/0037169-0", "55000"]])
        self.assertEqual(rr.review_row(ROW, [doc, own])["nivel"], "sustentado_relacao")  # own row preferred

    def test_amendment_extract_row_with_number_in_contract_column(self):
        row = dict(ROW, orgao="SECRETARIA MUNICIPAL DE CULTURA", numero_contrato_pncp="00008",
                   processo="6025.2024/0006872-0",
                   candidatos_sof="cod 3525 | nº 008/SMC-G/2025 | Cultura | principal 499.000,00 | e")
        doc = sheet([["SMC", "008/SMC-G/2025", "30/03/2026", "para fazer constar a prorrogação do ajuste",
                      "6025.2024/0006872-0", "263029.76", "EXTRATO DE ADITAMENTO"]], doc_id="SMC-2026")
        self.assertEqual(rr.review_row(row, [doc])["nivel"], "sustentado_relacao_aditamento")
        suffix = sheet([["02380-2025-PE/EM", "6025.2024/0006872-0", "499.000,00"]], doc_id="SMC-2025")
        row2 = dict(row, numero_contrato_pncp="02380-2025-PE",
                    candidatos_sof="cod 13746 | nº 02380-2025-PE | Cultura | principal 499.000,00 | e")
        self.assertEqual(rr.review_row(row2, [suffix])["nivel"], "sustentado_relacao")  # '/EM' suffix tolerated

    def test_amendment_own_number_is_not_the_contract(self):
        doc = sheet([["TERMO DE ADITAMENTO Nº 205/SME/2026 - TERMO DE CONTRATO 348/SME/2024", "6016.2026/0037169-0", "1000"]])
        self.assertEqual(rr.review_row(ROW, [doc])["nivel"], "relacao_divergente")

    def test_web_list_with_two_digit_year_and_joined_unit_tag(self):
        row = dict(ROW, orgao="SMSUB - SUBPREFEITURA CAPELA DO SOCORRO", numero_contrato_pncp="00045",
                   processo="6057.2024/0002656-9",
                   candidatos_sof="cod 28297 | nº 045/SUB-CS/2024 | Capela | principal 670.460,66 | e")
        text = ("CONTRATADA : OUTRA EMPRESA LTDA TERMO DE CONTRATO N°45/SUBCS/24 PROCESSO: 6057.2024/0002656-9 "
                "OBJETO: reforma do deck CONTRATADA: MACOR VALOR DO CONTRATO: R$ 670.460,66 "
                "TERMO DE CONTRATO N°46/SUBCS/24 PROCESSO: 6057.2024/0002921-5 data 12/08/24")
        doc = {"id": "SUB-CS-repositorio", "url": "https://example.gov.br/p", "titulo": "Repositório",
               "paginas": [{"n": 1, "metodo": "texto", "texto": text}]}
        self.assertEqual(rr.review_row(row, [doc])["proposta"], "28297")

    def test_sgm_web_list_with_process_before_the_number(self):
        row = dict(ROW, orgao="PMSP - SECRETARIA DO GOVERNO MUNICIPAL", numero_contrato_pncp="00006",
                   processo="6011.2024/0003778-0",
                   candidatos_sof="cod 1242 | nº 06/2025-SGM | Secretaria do Governo Municipal | principal 1.241.864,52 | e")
        text = ("Processo: 6011.2024/0003079-4 TERMO DE CONTRATO Nº 05/2025-SGM Valor: R$ 40.000,00 Termo de Aditamento 01 "
                "Processo: 6011.2024/0003778-0 TERMO DE CONTRATO Nº 06/2025-SGM Contratada: EMPRESA "
                "Valor: R$ 1.241.864,52 (um milhão). Termo de Aditamento 01 "
                "Processo: 6011.2025/0000056-0 TERMO DE CONTRATO Nº 07/2025-SGM")
        doc = {"id": "SGM-contratos", "url": "https://example.gov.br/sgm", "titulo": "Contratos SGM",
               "paginas": [{"n": 1, "metodo": "texto", "texto": text}]}
        self.assertEqual(rr.review_row(row, [doc])["proposta"], "1242")
        other_agency = dict(row, orgao="PMSP - SECRETARIA MUNICIPAL DE CULTURA")
        self.assertEqual(rr.review_row(other_agency, [doc])["proposta"], "pendente_sem_documento")

    def test_money_parsing(self):
        self.assertEqual(rr.money("15.399,96"), rr.money("15399.96"))
        self.assertEqual(rr.money("45000"), rr.money("45.000,00"))
        self.assertIsNone(rr.money("abc"))

    def test_main_only_touches_pending_rows_and_leaves_reviewer_blank(self):
        with tempfile.TemporaryDirectory() as d:
            sheet_path, docs_path = Path(d) / "s.csv", Path(d) / "d.jsonl"
            signed = dict(ROW, id="y", codigo_sof_correto="1234", revisor="Fernando")
            with sheet_path.open("w", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(ROW), delimiter=";")
                w.writeheader()
                w.writerows([ROW, signed])
            docs_path.write_text(json.dumps(sheet([["205/SME/2026", "6016.2026/0037169-0", "55000"]])) + "\n",
                                 encoding="utf-8")
            out, rep = Path(d) / "o.csv", Path(d) / "r.json"
            self.assertEqual(rr.main(["--planilha", str(sheet_path), "--documentos", str(docs_path),
                                      "--saida", str(out), "--relatorio", str(rep)]), 0)
            with out.open(encoding="utf-8-sig") as fh:
                rows = list(csv.DictReader(fh, delimiter=";"))
            self.assertEqual((rows[0]["codigo_sof_correto"], rows[0]["revisor"], rows[0]["data_revisao"]), ("9417", "", ""))
            self.assertTrue(rows[0]["observacao"].startswith(rr.PREFIX))
            self.assertEqual((rows[1]["codigo_sof_correto"], rows[1]["revisor"]), ("1234", "Fernando"))


if __name__ == "__main__":
    unittest.main()
