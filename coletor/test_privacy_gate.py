"""Adversarial tests for the privacy release gate and for the scrubber it audits."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect  # noqa: E402
import privacy_gate as gate  # noqa: E402

# Synthetic numbers with valid CPF check digits (not real people).
CPF = "52998224725"
CPF_FMT = "529.982.247-25"


def blocks(s: str) -> bool:
    return bool(gate.scan_text(s))


def kinds(s: str) -> list:
    return [k for k, _ in gate.scan_text(s)]


class GateDetects(unittest.TestCase):
    def test_contiguous_and_formatted(self):
        self.assertTrue(blocks(f"da empresa FULANA DE TAL {CPF}, CNPJ 12.345.678/0001-90"))
        self.assertTrue(blocks(f"portador do {CPF_FMT}"))

    def test_unusual_separators_and_unicode_digits(self):
        self.assertTrue(blocks("529 982 247 25"))
        self.assertTrue(blocks("529/982/247/25"))
        self.assertTrue(blocks("529.982.247–25"))          # en dash
        self.assertTrue(blocks("529 982 247-25"))  # no-break spaces
        self.assertTrue(blocks("５２９.９８２.２４７-２５"))    # full-width digits
        self.assertTrue(blocks("٥٢٩٩٨٢٢٤٧٢٥"))              # Arabic-Indic digits

    def test_label_catches_mistyped_or_partial(self):
        self.assertTrue(blocks("CPF: 12.345.678-9"))        # wrong length
        self.assertTrue(blocks("C.P.F. nº 111.222.333/44"))
        self.assertTrue(blocks("cpf 123456789"))

    def test_old_mei_business_name(self):
        self.assertTrue(blocks(f"MARIA APARECIDA DOS SANTOS {CPF}"))

    def test_invalid_and_masked_cpfs(self):
        self.assertEqual(kinds("portador do 123.456.789-00"), ["cpf_formatado"])  # wrong check digits
        self.assertTrue(blocks("CPF: ***. 123.456-**"))                            # seen in the 2026-12-02 history
        self.assertEqual(kinds("inscrita sob ***.123.456-**"), ["cpf_mascarado"])  # no label
        self.assertEqual(kinds("xxx.982.247-xx"), ["cpf_mascarado"])
        self.assertTrue(blocks("CPF •••.982.247-••"))

    def test_other_personal_documents(self):
        for s in ("RG 12.345.678-9", "R.G. nº 12345678X", "portador da Cédula de Identidade nº 23.456.789-0",
                  "PIS 123.45678.90-1", "NIT: 12345678901 2", "CNH nº 01234567890", "Título de Eleitor 0123 4567 8901",
                  "Passaporte FX123456"):
            self.assertIn("documento", kinds(s), s)

    def test_contact_and_bank_data(self):
        self.assertEqual(kinds("contato fulano.tal@gmail.com"), ["email_pessoal"])
        self.assertEqual(kinds("e-mail: ana@HOTMAIL.COM.BR"), ["email_pessoal"])
        self.assertEqual(kinds("tel. (11) 98765-4321"), ["celular"])
        self.assertEqual(kinds("whatsapp 11 98765 4321"), ["celular"])
        self.assertEqual(kinds("11987654322"), ["celular"])
        self.assertEqual(kinds("Banco do Brasil, agência 1234-5, conta corrente 12345-6"), ["dados_bancarios"])
        self.assertEqual(sorted(kinds("pagamento via chave PIX 11987654322")), ["celular", "dados_bancarios"])

    def test_personal_address(self):
        self.assertEqual(kinds("brasileiro, residente e domiciliado na Rua das Flores, 10"), ["endereco_pessoal"])
        self.assertEqual(kinds("domiciliada na Avenida Brasil, 500"), ["endereco_pessoal"])

    def test_phrase_rules_apply_to_data_not_to_documentation(self):
        text = "O scrubber remove o que vem depois de residente e domiciliado e de chave PIX."
        with tempfile.TemporaryDirectory() as d:
            for name, expected in (("doc.md", 0), ("dados.csv", 2), ("dados.json", 2)):
                p = Path(d) / name
                p.write_text(json.dumps({"objeto": text}) if name.endswith(".json") else text, encoding="utf-8")
                self.assertEqual(len(gate.scan_file(p)), expected, name)
            p = Path(d) / "doc2.md"
            p.write_text(f"Exemplo proibido: {CPF_FMT} e ana@gmail.com", encoding="utf-8")
            self.assertEqual(len(gate.scan_file(p)), 2)  # numbers and addresses still block in docs

    def test_hex_digests_are_not_personal_data(self):
        digest = "c3e51e9dca51198765432102c1b2a0f9e8d7c6b5a4f3e2d1c0b9a8f7e6d5c4b3"  # 11 digits inside
        self.assertEqual(len(digest), 64)
        self.assertEqual(gate.scan_text(f"sha256;{digest}"), [])
        self.assertEqual(kinds(f"tel 11987654322 sha256 {digest}"), ["celular"])   # outside the token still blocks
        self.assertEqual(kinds("ref ab11987654322cd"), ["celular"])                  # short hex-like token: no exemption

    def test_report_never_contains_the_text(self):
        found = gate.scan_text("de ANA SILVA, CPF: ***. 123.456-**, e-mail ana@gmail.com")
        self.assertTrue(found)
        for _, shape in found:
            self.assertNotIn("ANA", shape)
            self.assertNotIn("123", shape)
            self.assertNotIn("ana@", shape)


class GateDoesNotBlockLegitimateNumbers(unittest.TestCase):
    def test_company_and_administrative_identifiers(self):
        for s in ("CNPJ 12.345.678/0001-90", "CNPJ 12345678000190", "CPF/CNPJ: 12.345.678/0001-90",
                  "Processo SEI 6016.2025/0123456-7", "processo 6016.20250123456-7",
                  "valor de R$ 529.982.247,25", "R$ 334.062.000,00", "em 01/02/2026", "CPF [omitido]",
                  "[CPF omitido]", "[nº omitido]", "área de 120 m²", "12345678901",  # invalid check digits
                  "xxx.xxx.xxx-xx", "***.***.***-**",                                # fully masked: nothing exposed
                  "Contrato 2026NE012345-2026NE012346", "Nota de empenho 2026NE01234567",
                  "PIS/COFINS 1,65% e 7,6%", "PIS/PASEP", "médico residente", "residente e domiciliado [endereço omitido]",
                  "contato: gabinete@prefeitura.sp.gov.br", "comercial@empresa.com.br",
                  "Agência São Paulo de Desenvolvimento, por conta da contratada",
                  "chave PIX [omitida]", "Telefone da Subprefeitura: (11) 3397-1000", "RGF 2025", "item 12.3"):
            self.assertFalse(blocks(s), s)

    def test_landline_is_an_alert_not_a_block(self):
        s = "Telefone da Subprefeitura: (11) 3397-1000"
        self.assertFalse(blocks(s))
        self.assertEqual([k for k, _ in gate.scan_alerts(s)], ["telefone_fixo"])

    def test_github_run_ids_are_exempt_only_inside_their_url(self):
        run = "46895180176"  # a real Actions run id that happens to pass the CPF checksum
        self.assertTrue(gate.valid_cpf(run))
        url = f"https://github.com/Fernandosr85/fiscaliza-sp/actions/runs/{run}"
        self.assertEqual(gate.scan_text(f"A execução [{run}]({url}) foi cancelada."), [])
        self.assertEqual(gate.scan_text(f"Veja {url}."), [])
        self.assertEqual(kinds(f"Fornecedor {run}. Ver {url.replace(run, '123')}"), ["cpf_valido"])  # other id in URL
        self.assertEqual(kinds(f"Fornecedor {run}. Ver {url}"), ["cpf_valido"])  # same id, but outside the link
        self.assertEqual(kinds(f"[{run}](https://example.com/actions/runs/{run})"), ["cpf_valido", "cpf_valido"])

    def test_scanning_files_masks_digits_in_report(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.json"
            p.write_text(json.dumps({"registros": [{"id": "a", "objeto": f"Sr. X {CPF_FMT}"}]}), encoding="utf-8")
            found = gate.scan_file(p)
            self.assertEqual(len(found), 1)
            self.assertEqual(found[0]["local"], "registros[a].objeto")
            self.assertNotIn("529", found[0]["trecho"])
            self.assertEqual(gate.main([str(p)]), 1)

    def test_json_unicode_escapes_are_decoded(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.json"
            p.write_text('{"a": "\\uff15\\uff12\\uff19\\uff19\\uff18\\uff12\\uff12\\uff14\\uff17\\uff12\\uff15"}', encoding="utf-8")
            self.assertEqual(len(gate.scan_file(p)), 1)


class ScrubberPassesGate(unittest.TestCase):
    """Everything the scrubber outputs must pass the independent gate."""

    CASES = [
        f"da empresa FULANA DE TAL {CPF}, CNPJ 12.345.678/0001-90",
        f"do Sr. Fulano - CPF: {CPF_FMT}, para show",
        "CPF: ***. 123.456-**",
        "CPF nº 111.222.333/44 e CPF: 22.333.444-55",
        "C.P.F. nº 111.222.333/44",
        "529 982 247 25",
        "529.982.247–25",
        "５２９.９８２.２４７-２５",
        f"MARIA APARECIDA DOS SANTOS {CPF}",
        "portador do 123.456.789-00",
        "inscrita sob ***.123.456-** e xxx.982.247-xx",
        "RG 12.345.678-9, PIS 123.45678.90-1, CNH nº 01234567890, Passaporte FX123456",
        "contato fulano.tal@gmail.com, tel. (11) 98765-4321, whatsapp 11 98765 4321",
        "Banco do Brasil, agência 1234-5, conta corrente 12345-6; chave PIX fulano@gmail.com",
        "brasileiro, residente e domiciliado na Rua das Flores, 10, Vila X, CEP 05000-000, portador do RG 12.345.678-9",
        "domiciliada na Avenida Brasil, 500; contratada",
    ]

    def test_scrubbed_text_passes_gate(self):
        for c in self.CASES:
            out = collect.scrub_cpf(c)
            self.assertFalse(blocks(out), f"{c!r} -> {out!r}")

    def test_scrubber_keeps_administrative_numbers(self):
        s = "Processo 6016.20250123456-7, CNPJ 12.345.678/0001-90, R$ 529.982.247,25"
        self.assertEqual(collect.scrub_cpf(s), s)

    def test_scrubber_keeps_public_text(self):
        for s in ("Telefone da Subprefeitura: (11) 3397-1000", "contato: gabinete@prefeitura.sp.gov.br",
                  "PIS/COFINS 1,65%", "médico residente", "Contrato 2026NE012345"):
            self.assertEqual(collect.scrub_cpf(s), s)

    def test_scrubber_removes_the_address_not_the_rest(self):
        out = collect.scrub_cpf("Fulano, residente e domiciliado na Rua das Flores, 10, portador do RG 12.345.678-9, para show")
        self.assertIn("residente [endereço omitido]", out)
        self.assertNotIn("Flores", out)
        self.assertTrue(out.endswith("para show"))

    def test_names_lose_trailing_cpf(self):
        self.assertEqual(collect.scrub_name(f"MARIA APARECIDA DOS SANTOS {CPF}"), "MARIA APARECIDA DOS SANTOS")


class RepositoryIsClean(unittest.TestCase):
    def test_published_files_pass_gate(self):
        self.assertEqual(gate.main([]), 0)


if __name__ == "__main__":
    unittest.main()
