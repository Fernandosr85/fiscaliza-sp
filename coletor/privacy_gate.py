#!/usr/bin/env python3
"""Privacy release gate: blocks commits and deploys when published files may expose personal data.

This module is deliberately independent from the scrubbing code in collect.py: it shares no
regular expressions or helpers with it, so a bug in the scrubber cannot also blind this check.
It inspects the files exactly as they will be published (JSON is parsed, so Unicode escapes are
seen as characters; Unicode digits, dashes and spaces are normalised before matching).

Blocking findings
  cpf_valido        11 digits with valid CPF check digits, contiguous or grouped 3-3-3-2 with any
                    separator. Money amounts ("R$ 123.456.789,01") are ignored.
  cpf_formatado     ddd.ddd.ddd-dd even when the check digits are wrong (mistyped CPFs).
  cpf_mascarado     a CPF-shaped token with mask characters (*, x, •) and at least one visible digit.
  rotulo_cpf        the label "CPF" followed by digits or mask characters that are not a 14-digit CNPJ.
  documento         RG, PIS/PASEP/NIS/NIT, CNH, título de eleitor or passport labels followed by a number.
  email_pessoal     an e-mail address at a personal mail provider (gmail, hotmail, outlook, yahoo, ...).
  celular           a Brazilian mobile number (area code + 9 + 8 digits).
  dados_bancarios   bank branch and account numbers, or a PIX key.
  endereco_pessoal  "residente e domiciliado ..." and similar phrasing that introduces a personal address.

The two wording-only rules (PIX key mention, address phrasing) apply to data files, not to Markdown
documentation, which describes them; every rule that needs a number applies to all files.

Alerts (reported, not blocking): telefone_fixo, a landline-shaped number. Public offices publish
landlines; the count is printed so a sudden change is noticed.

Exemptions are contextual, never by value: an 11-digit GitHub Actions run/job/artifact id is ignored
only inside its own github.com URL, or as the text of a Markdown link to that same URL. Text already
replaced by the scrubber ("[CPF omitido]", "[endereço omitido]") does not match.

Reports never contain the matched text: only the file, the record and field, the kind, and the shape
of the match (digits shown as #, letters as x), because CI logs are public.

Usage: python coletor/privacy_gate.py [paths...]      (default: data diagnostico validacao sample docs)
Exit status 1 when anything blocks.
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TARGETS = ["data", "diagnostico", "validacao", "coletor/amostra_pncp.json", "README.md", "VALIDACAO.md"]
EXTENSIONS = {".json", ".csv", ".xml", ".md", ".txt"}

_DASHES = dict.fromkeys(map(ord, "‐‑‒–—―−﹘﹣－"), "-")
_SPACES = dict.fromkeys(map(ord, "     　"), " ")
_MASKCH = "*xX•"

_CONTIGUOUS = re.compile(r"(?<![0-9])[0-9]{11}(?![0-9])")
_GROUPED = re.compile(r"(?<![0-9])([0-9]{3})([^0-9A-Za-z]{1,2})([0-9]{3})([^0-9A-Za-z]{1,2})"
                      r"([0-9]{3})([^0-9A-Za-z]{1,2})([0-9]{2})(?![0-9])")
_FORMATTED = re.compile(r"(?<![0-9])[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}(?![0-9])")
_MASKED = re.compile(r"(?<![0-9A-Za-z])[0-9*xX•]{3}[.\s]{1,2}[0-9*xX•]{3}[.\s]{1,2}[0-9*xX•]{3}\s?-\s?[0-9*xX•]{2}"
                     r"(?![0-9A-Za-z])")
_LABEL = re.compile(r"\bC\.?\s?P\.?\s?F\b[^0-9A-Za-z\[\]*•]{0,4}(?:n[º°o.]?)?[^0-9A-Za-z\[\]*•]{0,4}"
                    r"([0-9*xX•][0-9*xX•.\-/ ]{0,24})", re.IGNORECASE)
_DOCUMENT = re.compile(r"(?:\bR\.?\s?G\.?(?=[\s:nº°.\-])|\bRegistro\s+Geral\b|\bC[ée]dula\s+de\s+Identidade\b|"
                       r"\bCarteira\s+de\s+Identidade\b|\bPIS\b|\bPASEP\b|\bNIS\b|\bNIT\b|\bCNH\b|"
                       r"\bT[íi]tulo\s+de\s+Eleitor\b|\bPassaporte\b)"
                       r"[^0-9A-Za-z\[\]]{0,6}(?:n[º°o.]?\s*)?((?:[A-Za-z]{2})?[0-9][0-9.\-/xX ]{4,18})", re.IGNORECASE)
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})")
PERSONAL_MAIL = {"gmail.com", "googlemail.com", "hotmail.com", "hotmail.com.br", "outlook.com", "outlook.com.br",
                 "live.com", "msn.com", "yahoo.com", "yahoo.com.br", "ymail.com", "icloud.com", "me.com",
                 "bol.com.br", "uol.com.br", "terra.com.br", "ig.com.br", "globo.com", "globomail.com",
                 "protonmail.com", "proton.me", "zipmail.com.br"}
_MOBILE = re.compile(r"(?<![0-9])(?:\(\s?[1-9][1-9]\s?\)\s?|[1-9][1-9][\s.-]?)9[0-9]{4}[\s.-]?[0-9]{4}(?![0-9])")
_LANDLINE = re.compile(r"(?<![0-9])(?:\(\s?[1-9][1-9]\s?\)\s?|[1-9][1-9][\s.-])[2-5][0-9]{3}[\s.-][0-9]{4}(?![0-9])")
_BANK = re.compile(r"\bag[êe]ncia\b[^\n]{0,20}?[0-9]{3,5}[^\n]{0,50}?\bconta\b[^\n]{0,25}?[0-9][0-9.\-]{3,}",
                   re.IGNORECASE)
_PIX = re.compile(r"\bchave\s+pix\b(?!\s*\[)", re.IGNORECASE)
_RESIDENCE = re.compile(r"\bresidente\s+e\s+domiciliad[oa]\b(?!\s*\[)"
                        r"|\b(?:residente|domiciliad[oa])\s+(?:na|no|à|a|em)\s+(?:rua|r\.|av\.?|avenida|travessa|"
                        r"alameda|estrada|praça|rodovia)\b", re.IGNORECASE)
# GitHub resource ids are 11-digit numbers too; about 1 in 100 passes the CPF checksum by chance.
_GITHUB_URL = re.compile(r"https://github\.com/[^\s)\]]*/actions/(?:runs|jobs|artifacts)/[0-9]+")
_GITHUB_LINK = re.compile(r"\[([0-9]+)\]\(https://github\.com/[^\s)]*/actions/(?:runs|jobs|artifacts)/\1\)")


def ascii_view(s: str) -> str:
    """Map every Unicode decimal digit to ASCII and normalise dashes/spaces (detection only)."""
    out = []
    for ch in s:
        if ch.isdecimal() and not ch.isascii():
            out.append(str(unicodedata.decimal(ch)))
        else:
            out.append(ch)
    return "".join(out).translate(_DASHES).translate(_SPACES)


def valid_cpf(digits: str) -> bool:
    if len(digits) != 11 or len(set(digits)) == 1:
        return False
    nums = [int(c) for c in digits]
    for size in (9, 10):
        total = sum(nums[i] * (size + 1 - i) for i in range(size))
        if (total * 10) % 11 % 10 != nums[size]:
            return False
    return True


def mask(s: str) -> str:
    """Shape of a match: digits as #, letters as x; nothing readable survives."""
    return re.sub(r"[^\W\d_]", "x", re.sub(r"[0-9]", "#", s))


def _blank(m) -> str:
    return " " * len(m.group())


# SHA-1/SHA-256 digests and similar hex tokens contain long digit runs that can look like phone numbers or
# CPFs; a run is ignored only inside a whole hex token of at least 32 characters.
_HEX_TOKEN = re.compile(r"(?<![0-9A-Za-z])[0-9a-fA-F]{32,}(?![0-9A-Za-z])")


def _without_github_ids(s: str) -> str:
    return _HEX_TOKEN.sub(_blank, _GITHUB_URL.sub(_blank, _GITHUB_LINK.sub(_blank, s)))


def _is_money(s: str, m) -> bool:
    return "," in m.group(6) or "R$" in s[max(0, m.start() - 4):m.start()]


def scan_text(s: str, phrases: bool = True) -> list[tuple[str, str]]:
    """Return (kind, masked shape) for every blocking finding in one string.

    phrases=False skips the two rules that match wording alone, with no number (a PIX key mention and
    the phrasing that introduces a personal address); documentation describes those rules in prose."""
    s = _without_github_ids(ascii_view(s))
    found = []
    for m in _CONTIGUOUS.finditer(s):
        if m.start() >= 5 and s[m.start() - 1] == "." and s[m.start() - 5:m.start() - 1].isdigit():
            continue  # SEI process number written without the slash: 6016.20250123456-7
        if valid_cpf(m.group()):
            found.append(("cpf_valido", mask(m.group())))
    for m in _GROUPED.finditer(s):
        if not _is_money(s, m) and valid_cpf("".join(m.group(i) for i in (1, 3, 5, 7))):
            found.append(("cpf_valido", mask(m.group())))
    for m in _FORMATTED.finditer(s):
        if not valid_cpf(re.sub(r"[^0-9]", "", m.group())):
            found.append(("cpf_formatado", mask(m.group())))
    for m in _MASKED.finditer(s):
        token = m.group()
        if any(c in _MASKCH for c in token) and any(c.isdigit() for c in token):
            found.append(("cpf_mascarado", mask(token)))
    for m in _LABEL.finditer(s):
        n = re.sub(r"[^0-9]", "", m.group(1))
        if n and len(n) != 14:  # "CPF/CNPJ: 12.345.678/0001-90" is a company
            found.append(("rotulo_cpf", mask(m.group())))
    for m in _DOCUMENT.finditer(s):
        if len(re.sub(r"[^0-9]", "", m.group(1))) >= 5:
            found.append(("documento", mask(m.group())))
    for m in _EMAIL.finditer(s):
        if m.group(1).lower() in PERSONAL_MAIL:
            found.append(("email_pessoal", "xxx@" + m.group(1).lower()))
    for m in _MOBILE.finditer(s):
        if not valid_cpf(re.sub(r"[^0-9]", "", m.group())):  # already reported as cpf_valido
            found.append(("celular", mask(m.group())))
    for m in _BANK.finditer(s):
        found.append(("dados_bancarios", mask(m.group())[:40]))
    if phrases:
        for m in _PIX.finditer(s):
            found.append(("dados_bancarios", mask(m.group())))
        for m in _RESIDENCE.finditer(s):
            found.append(("endereco_pessoal", mask(m.group())))
    return found


def scan_alerts(s: str) -> list[tuple[str, str]]:
    s = _without_github_ids(ascii_view(s))
    return [("telefone_fixo", mask(m.group())) for m in _LANDLINE.finditer(s)]


def _strings(obj, path=""):
    if isinstance(obj, str):
        yield path, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from _strings(v, f"{path}.{k}" if path else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            ident = v.get("id") if isinstance(v, dict) and isinstance(v.get("id"), str) else str(i)
            yield from _strings(v, f"{path}[{ident}]")


def _pieces(path: Path):
    raw = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix == ".json":
        try:
            return list(_strings(json.loads(raw)))
        except ValueError:
            pass
    return [(f"linha {i}", line) for i, line in enumerate(raw.splitlines(), 1)]


def scan_file(path: Path, alerts: list | None = None) -> list[dict]:
    findings = []
    phrases = path.suffix != ".md"  # documentation may describe the phrase rules; data files may not
    for where, s in _pieces(path):
        for kind, shape in scan_text(s, phrases):
            findings.append({"arquivo": str(path), "local": where, "tipo": kind, "trecho": shape})
        if alerts is not None:
            alerts.extend({"arquivo": str(path), "local": where, "tipo": k, "trecho": sh} for k, sh in scan_alerts(s))
    return findings


def iter_files(targets):
    for t in targets:
        p = Path(t) if Path(t).is_absolute() else ROOT / t
        if p.is_file():
            yield p
        elif p.is_dir():
            yield from sorted(f for f in p.rglob("*") if f.is_file() and f.suffix in EXTENSIONS)


def main(argv=None) -> int:
    targets = (argv if argv is not None else sys.argv[1:]) or DEFAULT_TARGETS
    files = list(iter_files(targets))
    alerts: list = []
    findings = [f for path in files for f in scan_file(path, alerts)]
    print(f"Barreira de privacidade: {len(files)} arquivos inspecionados, {len(findings)} achados bloqueantes, "
          f"{len(alerts)} alertas (telefone fixo).")
    for f in findings[:50]:
        print(f"  BLOQUEIO {f['tipo']} em {f['arquivo']} {f['local']}: {f['trecho']}")
    if len(findings) > 50:
        print(f"  … e mais {len(findings) - 50}.")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
