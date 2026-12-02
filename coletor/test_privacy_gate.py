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


class GateDoesNotBlockLegitimateNumbers(unittest.TestCase):
    def test_company_and_administrative_identifiers(self):
        for s in ("CNPJ 12.345.678/0001-90", "CNPJ 12345678000190", "CPF/CNPJ: 12.345.678/0001-90",
                  "Processo SEI 6016.2025/0123456-7", "processo 6016.20250123456-7",
                  "valor de R$ 529.982.247,25", "R$ 334.062.000,00", "em 01/02/2026", "CPF [omitido]",
                  "[CPF omitido]", "[nº omitido]", "área de 120 m²", "12345678901"):  # last: invalid check digits
            self.assertFalse(blocks(s), s)

    def test_github_run_ids_are_exempt_only_inside_their_url(self):
        run = "46895180176"  # a real Actions run id that happens to pass the CPF checksum
        self.assertTrue(gate.valid_cpf(run))
        url = f"https://github.com/Fernandosr85/fiscaliza-sp/actions/runs/{run}"
        self.assertEqual(gate.scan_text(f"A execução [{run}]({url}) foi cancelada."), [])
        kinds = lambda text: [k for k, _ in gate.scan_text(text)]
        self.assertEqual(kinds(f"Fornecedor {run}. Ver {url.replace(run, '123')}"), ["cpf_valido"])  # other id in URL
        self.assertTrue(gate.scan_text(f"CPF {run} https://example.com/actions/runs/{run}"))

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
    ]

    def test_scrubbed_text_passes_gate(self):
        for c in self.CASES:
            out = collect.scrub_cpf(c)
            self.assertFalse(blocks(out), f"{c!r} -> {out!r}")

    def test_scrubber_keeps_administrative_numbers(self):
        s = "Processo 6016.20250123456-7, CNPJ 12.345.678/0001-90, R$ 529.982.247,25"
        self.assertEqual(collect.scrub_cpf(s), s)

    def test_names_lose_trailing_cpf(self):
        self.assertEqual(collect.scrub_name(f"MARIA APARECIDA DOS SANTOS {CPF}"), "MARIA APARECIDA DOS SANTOS")


class RepositoryIsClean(unittest.TestCase):
    def test_published_files_pass_gate(self):
        self.assertEqual(gate.main([]), 0)


if __name__ == "__main__":
    unittest.main()
