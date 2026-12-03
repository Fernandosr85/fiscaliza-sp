"""Positive and negative cases for the documentary evidence rules (revisao_documental.py)."""
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import revisao_documental as rd  # noqa: E402

ROW = {"id": "49269244000163-2-001030/2026", "numero_contrato_pncp": "02168-2026-PE/EM",
       "processo": "6025.2026/0008684-6", "cnpj_fornecedor": "12345678000195", "valor_global": "27.000,00",
       "candidatos_sof": "cod 14962 | nº 02168-2026-PE | Secretaria Municipal de Cultura | principal 27.000,00 | "
                         "empenhado líq. 27.000,00 | pago 27.000,00",
       "codigo_sof_correto": "", "evidencia_url": "", "evidencia_descricao": "", "observacao": ""}
TERMO = ("TERMO DE CONTRATO Nº 02168-2026-PE/EM\nPROCESSO SEI 6025.2026/0008684-6\nCONTRATADA: EMPRESA X LTDA, "
         "CNPJ 12.345.678/0001-95\nCLÁUSULA QUARTA - DO VALOR: R$ 27.000,00\nDocumento assinado eletronicamente")


def doc(text, origem="contrato", titulo="Contrato", url="https://pncp.gov.br/pncp-api/v1/x/arquivos/1", metodo="texto"):
    return {"id": ROW["id"], "origem": origem, "titulo": titulo, "tipo_pncp": "", "url": url, "status": "ok",
            "paginas": [{"n": 1, "metodo": metodo, "texto": text}]}


def row(**kw):
    return {**ROW, **kw}


class NumberTests(unittest.TestCase):
    def test_parse_formats(self):
        self.assertEqual(rd.parse_number("02168-2026-PE/EM")[:2], (2168, 2026))
        self.assertEqual(rd.parse_number("001/CRSO/2025")[:2], (1, 2025))
        self.assertEqual(rd.parse_number("2024/7504 - IG")[:2], (7504, 2024))
        self.assertEqual(rd.parse_number("141/024/EM")[:2], (141, 2024))
        self.assertEqual(rd.parse_number("00052")[:2], (52, None))
        self.assertIsNone(rd.parse_number("(sem número)"))

    def test_small_numbers_need_their_year_or_tag_next_to_them(self):
        text = "Lei nº 14.133, de 1º de abril de 2021; item 1 de 2025; CONTRATO Nº 001/CRSO/2025"
        hits = rd.number_hits(text, 1, 2025, {"CRSO"})
        self.assertEqual([(y, ctx) for _, y, ctx in hits], [(2025, True)])

    def test_sequence_inside_a_longer_number_does_not_count(self):
        self.assertEqual(rd.number_hits("processo 6025.2026/0021680 e nota 12168/2026", 2168, 2026, {"PE"}), [])


class DecisionTests(unittest.TestCase):
    def test_signed_contract_with_number_year_process_cnpj_value_is_sustained(self):
        d = rd.decide(row(), [doc(TERMO)])
        self.assertEqual((d["codigo_sof_correto"], d["nivel"]), ("14962", "sustentado"))
        self.assertIn("Termo de contrato", d["evidencia_descricao"])
        self.assertIn("#page=1", d["evidencia_url"])
        self.assertIn("conferência humana pendente", d["observacao"])

    def test_zero_width_characters_inside_the_number_are_ignored(self):
        text = TERMO.replace("Nº 02168-2026-PE/EM", "N​º 02168-​2026-PE/EM​")
        self.assertEqual(rd.decide(row(), [doc(text)])["nivel"], "sustentado")

    def test_description_names_where_the_document_was_published(self):
        url = "https://contratos.comprasnet.gov.br/storage/contrato/1_00005_2025/a.pdf"
        d = rd.decide(row(), [doc(TERMO, url=url)])
        self.assertIn("arquivo do contrato no Contratos.gov.br", d["evidencia_descricao"])
        self.assertIn("no PNCP", rd.decide(row(), [doc(TERMO)])["evidencia_descricao"])

    def test_same_value_and_process_but_different_number_is_not_proof(self):
        other = TERMO.replace("02168-2026-PE/EM", "02175-2026-PE/EM")
        d = rd.decide(row(), [doc(other)])
        self.assertEqual(d["codigo_sof_correto"], "pendente_sem_documento")

    def test_number_with_another_year_is_inconclusive(self):
        d = rd.decide(row(), [doc(TERMO.replace("02168-2026-PE/EM", "02168-2025-PE/EM"))])
        self.assertEqual(d["codigo_sof_correto"], "indeterminado")
        self.assertIn("outro ano", d["evidencia_descricao"])

    def test_draft_or_purchase_document_is_never_enough(self):
        d = rd.decide(row(), [doc("MINUTA\n" + TERMO, titulo="Minuta do contrato")])
        self.assertEqual(d["codigo_sof_correto"], "indeterminado")
        self.assertIn("minuta", d["evidencia_descricao"].lower())
        d = rd.decide(row(), [doc(TERMO, origem="compra", titulo="Edital")])
        self.assertEqual(d["codigo_sof_correto"], "indeterminado")

    def test_value_conflict_in_the_contract_is_inconclusive_but_amendments_may_differ(self):
        d = rd.decide(row(), [doc(TERMO.replace("27.000,00", "33.000,00"))])
        self.assertEqual(d["codigo_sof_correto"], "indeterminado")
        aditivo = TERMO.replace("TERMO DE CONTRATO", "PRIMEIRO TERMO ADITIVO AO CONTRATO").replace("27.000,00", "6.750,00")
        d = rd.decide(row(), [doc(aditivo, origem="termo", titulo="Termo Aditivo")])
        self.assertEqual(d["codigo_sof_correto"], "14962")

    def test_two_supported_candidates_cannot_be_told_apart(self):
        two = ROW["candidatos_sof"] + " || cod 99 | nº 02168-2026-PE | Outro | principal 27.000,00 | empenhado líq. 0,00 | pago 0,00"
        d = rd.decide(row(candidatos_sof=two), [doc(TERMO)])
        self.assertEqual(d["codigo_sof_correto"], "indeterminado")

    def test_unnumbered_candidate_is_never_linked_by_value(self):
        only = "cod 268 | nº (sem número) | Cultura | principal 27.000,00 | empenhado líq. 0,00 | pago 0,00"
        d = rd.decide(row(candidatos_sof=only), [doc(TERMO)])
        self.assertEqual(d["codigo_sof_correto"], "indeterminado")  # never the code, even with value and process equal
        self.assertIn("sem número 268", d["observacao"])

    def test_no_documents(self):
        d = rd.decide(row(), [])
        self.assertEqual((d["codigo_sof_correto"], d["nivel"]), ("pendente_sem_documento", "sem_documento"))

    def test_scanned_page_read_by_ocr_counts_and_is_labelled(self):
        d = rd.decide(row(), [doc(TERMO, metodo="ocr")])
        self.assertEqual(d["codigo_sof_correto"], "14962")
        self.assertIn("OCR", d["evidencia_descricao"])

    def test_process_check_digit_difference_is_reported(self):
        d = rd.decide(row(), [doc(TERMO.replace("0008684-6", "0008684-8"))])
        self.assertEqual(d["codigo_sof_correto"], "14962")
        self.assertIn("dígito final diferente", d["observacao"])

    def test_previous_decisions_are_kept_and_compared(self):
        d = rd.decide(row(codigo_sof_correto="indeterminado", evidencia_url="https://x/rel.pdf#page=19",
                          evidencia_descricao="Relação oficial: valor diferente."), [doc(TERMO)])
        self.assertEqual(d["codigo_sof_correto"], "indeterminado")
        self.assertEqual(d["evidencia_url"], "https://x/rel.pdf#page=19")
        self.assertIn("esta revisão encontrou", d["observacao"])
        d = rd.decide(row(codigo_sof_correto="14962", evidencia_url="https://x/rel.pdf"), [])
        self.assertEqual((d["codigo_sof_correto"], d["nivel"]), ("14962", "anterior_nao_reconfirmado"))
        d = rd.decide(row(codigo_sof_correto="14962"), [doc(TERMO)])
        self.assertIn("confirma a sugestão anterior", d["observacao"])

    def test_descriptions_never_copy_document_text(self):
        text = TERMO + "\nREPRESENTANTE: FULANO DE TAL, CPF 529.982.247-25"
        d = rd.decide(row(), [doc(text)])
        for field in ("evidencia_descricao", "observacao"):
            self.assertNotIn("FULANO", d[field])
            self.assertNotIn("529", d[field])
        self.assertIn("dados pessoais", d["observacao"])

    def test_unit_word_only_when_the_sof_number_has_no_unit_tag(self):
        text = "TERMO DE CONTRATO Nº 25/SMPED/2026 PROCESSO"
        self.assertEqual(rd.number_hits(text, 25, 2026, frozenset()), [])
        self.assertEqual(rd.number_hits(text, 25, 2026, frozenset(), unit_word=True)[0][1], 2026)
        self.assertEqual(rd.number_hits("CONTRATO Nº 25/SMPED/COGEL/2026", 25, 2026, frozenset(), unit_word=True), [])

    def test_untagged_sof_number_is_found_and_flagged(self):
        r = row(numero_contrato_pncp="00025", processo="6065.2026/0000033-8", valor_global="90.534,60",
                candidatos_sof="cod 16130 | nº 025/2026 | SMPED | principal 90.534,60 | empenhado líq. 90.534,60")
        d = doc("TERMO DE CONTRATO Nº 25/SMPED/2026 PROCESSO ELETRÔNICO Nº 6065.2026/0000033-8 VALOR R$ 90.534,60")
        out = rd.decide(r, [d])
        self.assertEqual(out["codigo_sof_correto"], "16130")
        self.assertIn("não traz a sigla da unidade", out["evidencia_descricao"])

    def test_sof_candidates_without_number_give_indeterminate(self):
        r = row(numero_contrato_pncp="00110", processo="6012.2026/0012430-5", valor_global="1.192.728,15",
                candidatos_sof="cod 27143 | nº  | SMSUB | principal 1.192.728,15 | empenhado líq. 1,00")
        d = doc("TERMO DE CONTRATO Nº 110/SMSUB/COGEL/2026 PROCESSO SEI Nº 6012.2026/0012430-5 VALOR R$ 1.192.728,15")
        out = rd.decide(r, [d])
        self.assertEqual((out["codigo_sof_correto"], out["nivel"]), ("indeterminado", "sem_numero_no_sof"))
        self.assertIn("27143", out["evidencia_descricao"])

class MainTests(unittest.TestCase):
    def test_sheet_columns_rows_and_order_are_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            sheet = Path(tmp) / "s.csv"
            cols = ["amostra", "id", "numero_contrato_pncp", "processo", "cnpj_fornecedor", "valor_global", "candidatos_sof",
                    "codigo_sof_correto", "evidencia_url", "evidencia_descricao", "revisor", "data_revisao", "observacao"]
            rows = [{**{c: "" for c in cols}, **{k: v for k, v in ROW.items() if k in cols}, "amostra": "F"},
                    {**{c: "" for c in cols}, **{k: v for k, v in ROW.items() if k in cols}, "amostra": "F", "id": "z"}]
            with sheet.open("w", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, fieldnames=cols, delimiter=";")
                w.writeheader()
                w.writerows(rows)
            docs = Path(tmp) / "d.jsonl"
            docs.write_text(json.dumps(doc(TERMO), ensure_ascii=False) + "\n", encoding="utf-8")
            out, rep = Path(tmp) / "o.csv", Path(tmp) / "r.json"
            self.assertEqual(rd.main(["--planilha", str(sheet), "--documentos", str(docs), "--saida", str(out),
                                      "--relatorio", str(rep)]), 0)
            with out.open(encoding="utf-8-sig", newline="") as f:
                got = list(csv.DictReader(f, delimiter=";"))
            self.assertEqual([r["id"] for r in got], [ROW["id"], "z"])
            self.assertEqual(list(got[0].keys()), cols)
            self.assertEqual((got[0]["codigo_sof_correto"], got[1]["codigo_sof_correto"]), ("14962", "pendente_sem_documento"))
            self.assertEqual((got[0]["revisor"], got[0]["data_revisao"]), ("", ""))


    def test_a_code_proposed_for_two_rows_is_flagged_on_both(self):
        out = [{"id": "a", "numero_contrato_pncp": "01307-2025-PE", "codigo_sof_correto": "11316", "observacao": "x"},
               {"id": "b", "numero_contrato_pncp": "2024/6627 - IG", "codigo_sof_correto": "11316", "observacao": "y"},
               {"id": "c", "numero_contrato_pncp": "1", "codigo_sof_correto": "indeterminado", "observacao": "z"}]
        report = [{"id": r["id"], "observacao": r["observacao"]} for r in out]
        rd.flag_repeated_codes(out, report)
        self.assertIn("2024/6627 - IG (b)", out[0]["observacao"])
        self.assertIn("01307-2025-PE (a)", out[1]["observacao"])
        self.assertEqual(out[2]["observacao"], "z")
        self.assertTrue(report[0]["codigo_repetido"] and report[1]["codigo_repetido"])
        self.assertNotIn("codigo_repetido", report[2])

if __name__ == "__main__":
    unittest.main()
