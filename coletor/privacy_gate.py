#!/usr/bin/env python3
"""Privacy release gate: blocks commits and deploys when published files may expose CPFs.

This module is deliberately independent from the scrubbing code in collect.py: it shares no
regular expressions or helpers with it, so a bug in the scrubber cannot also blind this check.
It inspects the files exactly as they will be published (JSON is parsed, so Unicode escapes are
seen as characters).

Blocking findings
  cpf_valido   an 11-digit number whose CPF check digits are valid, written contiguously or grouped
               3-3-3-2 with any separator (dots, dashes, slashes, spaces, Unicode dashes/NBSP),
               including non-ASCII decimal digits. Money amounts ("R$ 123.456.789,01") are ignored.
  rotulo_cpf   the label "CPF" followed by digits that are not a 14-digit CNPJ (catches mistyped CPFs).

Findings are printed with every digit masked, so the gate never leaks what it finds into logs.

Usage: python coletor/privacy_gate.py [paths...]      (default: data diagnostico validacao sample)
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
_SPACES = dict.fromkeys(map(ord, "     　"), " ")
_CONTIGUOUS = re.compile(r"(?<![0-9])[0-9]{11}(?![0-9])")
_GROUPED = re.compile(r"(?<![0-9])([0-9]{3})([^0-9A-Za-z]{1,2})([0-9]{3})([^0-9A-Za-z]{1,2})"
                      r"([0-9]{3})([^0-9A-Za-z]{1,2})([0-9]{2})(?![0-9])")
# GitHub resource ids (workflow runs, jobs, artifacts) are 11-digit numbers too; about 1 in 100 passes the CPF
# checksum by chance. A number is exempt only when the same text carries it inside such a GitHub URL.
_GITHUB_ID = re.compile(r"github\.com/[^\s)\]]*/actions/(?:runs|jobs|artifacts)/([0-9]+)")
_LABEL = re.compile(r"\bC\.?\s?P\.?\s?F\b[^0-9A-Za-z\[\]]{0,4}(?:n[º°o.]?)?[^0-9A-Za-z\[\]]{0,4}"
                    r"([0-9][0-9.\-/ ]{0,24})", re.IGNORECASE)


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
    return re.sub(r"[0-9]", "#", s)


def scan_text(s: str) -> list[tuple[str, str]]:
    """Return (kind, masked excerpt) for every blocking finding in one string."""
    s = ascii_view(s)
    found = []
    github_ids = set(_GITHUB_ID.findall(s))
    for m in _CONTIGUOUS.finditer(s):
        if m.group() in github_ids:
            continue
        if m.start() >= 5 and s[m.start() - 1] == "." and s[m.start() - 5:m.start() - 1].isdigit():
            continue  # SEI process number written without the slash: 6016.20250123456-7
        if valid_cpf(m.group()):
            found.append(("cpf_valido", mask(s[max(0, m.start() - 30):m.end() + 10])))
    for m in _GROUPED.finditer(s):
        last_sep = m.group(6)
        before = s[max(0, m.start() - 4):m.start()]
        if "," in last_sep or "R$" in before:  # Brazilian money amount, not a CPF
            continue
        if valid_cpf("".join(m.group(i) for i in (1, 3, 5, 7))):
            found.append(("cpf_valido", mask(s[max(0, m.start() - 30):m.end() + 10])))
    for m in _LABEL.finditer(s):
        n = re.sub(r"[^0-9]", "", m.group(1))
        if len(n) != 14:  # "CPF/CNPJ: 12.345.678/0001-90" is a company
            found.append(("rotulo_cpf", mask(s[max(0, m.start() - 20):m.end() + 5])))
    return found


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


def scan_file(path: Path) -> list[dict]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    findings = []
    if path.suffix == ".json":
        try:
            pieces = list(_strings(json.loads(raw)))
        except ValueError:
            pieces = [("", raw)]
    else:
        pieces = [(f"linha {i}", line) for i, line in enumerate(raw.splitlines(), 1)]
    for where, s in pieces:
        for kind, excerpt in scan_text(s):
            findings.append({"arquivo": str(path), "local": where, "tipo": kind, "trecho": excerpt})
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
    findings = [f for path in files for f in scan_file(path)]
    print(f"Barreira de privacidade: {len(files)} arquivos inspecionados, {len(findings)} achados bloqueantes.")
    for f in findings[:50]:
        print(f"  BLOQUEIO {f['tipo']} em {f['arquivo']} {f['local']}: …{f['trecho']}…")
    if len(findings) > 50:
        print(f"  … e mais {len(findings) - 50}.")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
