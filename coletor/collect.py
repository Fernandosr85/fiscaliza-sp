#!/usr/bin/env python3
"""Fiscaliza SP: collector for São Paulo municipal contracts published on PNCP.

Standard library only (Python 3.10+). Typical use:

    python coletor/collect.py                     # incremental update (last 45 days)
    python coletor/collect.py --inicio 2021-01-01 # full backfill
    python coletor/collect.py --amostra           # rebuild site data from the bundled real sample

Outputs (written atomically to ./data):
    contratos.json  full dataset consumed by the website
    meta.json       run summary (coverage, pending details, errors)
    contratos.csv   spreadsheet-friendly export (semicolon, UTF-8 BOM)
    novos.xml       RSS feed with the most recently published contracts
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import hashlib
import json
import os
import re
import unicodedata
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

import atribuicao
import repeticoes

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
DATA_DIR = REPO / "data"
ORGAOS_FILE = ROOT / "orgaos.json"
SAMPLE_FILE = ROOT / "amostra_pncp.json"

API_CONSULTA = "https://pncp.gov.br/api/consulta/v1"
API_PNCP = "https://pncp.gov.br/api/pncp/v1"
DEFAULT_SITE_URL = "https://fernandosr85.github.io/fiscaliza-sp/"
USER_AGENT = "FiscalizaSP/0.2 (+https://github.com/Fernandosr85/fiscaliza-sp; public-interest research)"

IBGE_SAO_PAULO = "3550308"
BACKFILL_START = dt.date(2021, 1, 1)
WINDOW_DAYS = 90
PAGE_SIZE = 500
TZ_SP = dt.timezone(dt.timedelta(hours=-3))

CONTRACT_ID = re.compile(r"(\d{14})-2-(\d+)/(\d{4})")
PURCHASE_ID = re.compile(r"(\d{14})-1-(\d+)/(\d{4})")

# Fields filled by the detail step; preserved when a contract is re-collected.
DETAIL_FIELDS = ("termos", "arquivos", "modalidade", "amparo", "valor_homologado",
                 "detalhes_em", "detalhes_ref", "sof")


def log(*parts):
    print(*parts, flush=True)


# --------------------------------------------------------------------------- HTTP

class OutOfTime(RuntimeError):
    """Raised when the run's time budget is exhausted."""


class RateGate:
    """Pause shared by every client of a run when PNCP answers 429 (too many requests).

    Each 429 sets a common pause (Retry-After when given, otherwise 30 s doubling up to 5 min);
    a successful answer resets the doubling. All workers wait for the pause before their next call,
    so a rate limit slows the whole run down instead of being hammered by retries."""

    BASE, CAP = 30.0, 300.0

    def __init__(self, clock=time.monotonic, sleep=time.sleep):
        import threading
        self.clock, self.sleep = clock, sleep
        self.lock = threading.Lock()
        self.resume_at = 0.0
        self.streak = 0
        self.pauses = 0
        self.paused_seconds = 0.0

    def wait(self, deadline: float | None = None):
        """Sleep until the common pause ends (never past the run's deadline)."""
        with self.lock:
            until = self.resume_at if deadline is None else min(self.resume_at, deadline)
            delay = until - self.clock()
        if delay > 0:
            self.sleep(delay)

    def throttle(self, retry_after: float | None = None):
        with self.lock:
            pause = min(max(retry_after or 0.0, self.BASE * 2 ** self.streak), self.CAP)
            self.streak += 1
            until = self.clock() + pause
            if until > self.resume_at:
                self.paused_seconds += until - max(self.resume_at, self.clock())
                self.resume_at = until
                self.pauses += 1

    def ok(self):
        with self.lock:
            self.streak = 0


class Api:
    """Small PNCP client with retries, polite delay, time budget and a circuit breaker."""

    def __init__(self, delay: float = 0.3, opener=urllib.request.urlopen, sleep=time.sleep,
                 attempts: int = 3, timeout: float = 30, deadline: float | None = None, clock=time.monotonic,
                 gate: RateGate | None = None):
        self.delay = delay
        self.gate = gate
        self.opener = opener
        self.sleep = sleep
        self.attempts = attempts
        self.timeout = timeout
        self.deadline = deadline
        self.clock = clock
        self.requests = 0
        self.consecutive_failures = 0
        self.errors: dict = {}  # failed attempts by kind ('504', 'timeout', 'rede', ...), retries included

    def out_of_time(self) -> bool:
        return self.deadline is not None and self.clock() >= self.deadline

    @property
    def unavailable(self) -> bool:
        """True after several calls in a row failed even with retries (PNCP likely down)."""
        return self.consecutive_failures >= 4

    def get(self, url: str, params: dict | None = None):
        """Return parsed JSON, or None for 204/404 (no content)."""
        if params:
            url = url + "?" + urllib.parse.urlencode(params)
        last_error = None
        for attempt in range(self.attempts):
            if self.out_of_time():
                raise OutOfTime("tempo máximo da execução atingido")
            if self.requests:
                self.sleep(self.delay)
            if self.gate:
                self.gate.wait(self.deadline)
                if self.out_of_time():
                    raise OutOfTime("tempo máximo da execução atingido")
            self.requests += 1
            try:
                req = urllib.request.Request(url, headers={"Accept": "application/json",
                                                           "User-Agent": USER_AGENT})
                with self.opener(req, timeout=self.timeout) as resp:
                    body = b"" if resp.status == 204 else resp.read()
                self.consecutive_failures = 0
                if self.gate:
                    self.gate.ok()
                return json.loads(body) if body.strip() else None
            except urllib.error.HTTPError as exc:
                if exc.code in (204, 404):
                    self.consecutive_failures = 0
                    return None
                self._count(str(exc.code))
                if exc.code not in (429, 500, 502, 503, 504):
                    raise
                last_error = exc
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                wait = min(float(retry_after), 60) if retry_after and retry_after.isdigit() else 3 * (attempt + 1)
                if exc.code == 429 and self.gate:  # rate limit: everybody pauses, nobody retries early
                    self.gate.throttle(float(retry_after) if retry_after and retry_after.isdigit() else None)
                    wait = 0
            except (OSError, ValueError) as exc:
                self._count("timeout" if isinstance(exc, TimeoutError) or "timed out" in str(exc)
                            else "json" if isinstance(exc, ValueError) else "rede")
                last_error = exc
                wait = 3 * (attempt + 1)
            if attempt + 1 < self.attempts:
                log(f"  tentativa {attempt + 1} falhou ({last_error}); nova tentativa em {wait:.0f}s")
                if wait:
                    self.sleep(wait)
        self.consecutive_failures += 1
        self._count("falha_final")
        raise RuntimeError(f"Falha ao consultar {url}: {last_error}")

    def _count(self, kind: str):
        self.errors[kind] = self.errors.get(kind, 0) + 1


# --------------------------------------------------------------------------- normalization

def digits(value) -> str:
    return re.sub(r"\D", "", str(value or ""))


def text(value) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


# CPFs must never be republished (LGPD data minimisation), even when the source text contains them.
# tolerant: sources mistype CPFs or publish them partially masked ("***.123.456-**")
CPF_LABELLED = re.compile(r"C\.?\s?P\.?\s?F[\s:nº°o.\-/]*[\d*xX•][\d.\-/*xX• ]{5,18}[\d*xX•]", re.I)
CPF_FORMATTED = re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")
CPF_IN_NAME = re.compile(r"\s*\b\d{11}\b")  # MEI business names: "NOME DA PESSOA 12345678900"
# Unlabelled numbers, e.g. "da empresa NOME DA PESSOA 12345678901, CNPJ ...": masked when the CPF check
# digits are valid. Not preceded by "." or "/" so SEI process numbers (6016.20250123456-7) are kept.
CPF_BARE = re.compile(r"(?<![\d./])\d{11}(?!\d)")
CPF_GROUPED_ANY = re.compile(r"(?<![\d])\d{3}[^\w,]{1,2}\d{3}[^\w,]{1,2}\d{3}[^\w,]{1,2}\d{2}(?!\d)")


def cpf_checksum(digits_only: str) -> bool:
    if len(digits_only) != 11 or len(set(digits_only)) == 1:
        return False
    n = [int(c) for c in digits_only]
    return all(n[k] == (sum(n[i] * (k + 1 - i) for i in range(k)) * 10) % 11 % 10 for k in (9, 10))


# Other personal data in free text (the independent gate in privacy_gate.py blocks the same categories).
CPF_MASKED = re.compile(r"(?<!\w)[\d*xX•]{3}[.\s]{1,2}[\d*xX•]{3}[.\s]{1,2}[\d*xX•]{3}\s?-\s?[\d*xX•]{2}(?!\w)")
DOC_LABELLED = re.compile(r"(\b(?:R\.?\s?G\.?(?=[\s:nº°.\-])|Registro\s+Geral|C[ée]dula\s+de\s+Identidade|Carteira\s+de\s+"
                          r"Identidade|PIS|PASEP|NIS|NIT|CNH|T[íi]tulo\s+de\s+Eleitor|Passaporte)(?![A-Za-z]))[\s:nº°o.\-/]*"
                          r"((?:[A-Za-z]{2})?\d[\d.\-/xX ]{3,18}[\dxX])", re.I)
PERSONAL_EMAIL = re.compile(r"[\w.%+-]+@(?:gmail|googlemail|hotmail|outlook|live|msn|yahoo|ymail|icloud|me|bol|uol|terra|"
                            r"ig|globo|globomail|protonmail|proton|zipmail)\.(?:com\.br|com|me)\b", re.I)
MOBILE = re.compile(r"(?<!\d)(?:\(\s?[1-9][1-9]\s?\)\s?|[1-9][1-9][\s.-]?)9\d{4}[\s.-]?\d{4}(?!\d)")
BANK = re.compile(r"\bag[êe]ncia\b[^\n]{0,20}?\d{3,5}[^\n]{0,50}?\bconta\b[^\n]{0,25}?\d[\d.\-]{3,}", re.I)
PIX = re.compile(r"\bchave\s+pix\b(?!\s*\[)[\s:]*[^\s,;]*", re.I)
ADDRESS_INTRO = re.compile(r"\b(?:residente\s+e\s+domiciliad[oa]|(?:residente|domiciliad[oa])\s+(?:na|no|à|a|em)\s+"
                           r"(?:rua|r\.|av\.?|avenida|travessa|alameda|estrada|praça|rodovia)\b)(?!\s*\[)", re.I)
ADDRESS_END = re.compile(r",\s*(?:portador|inscrit|CPF|C\.P\.F|RG|neste|doravante|denominad)|;|\n", re.I)


def _ascii_digits(s: str) -> str:
    return "".join(str(unicodedata.decimal(c)) if c.isdecimal() and not c.isascii() else c for c in s)


def _scrub_address(s: str) -> str:
    out, pos = [], 0
    for m in ADDRESS_INTRO.finditer(s):
        if m.start() < pos:
            continue
        end = ADDRESS_END.search(s, m.end())
        stop = min(end.start() if end else len(s), m.end() + 160)
        out.append(s[pos:m.start()] + "residente [endereço omitido]")
        pos = stop
    return "".join(out) + s[pos:]


def scrub_cpf(value) -> str:
    """Remove CPFs and other personal identifiers from free text (name kept for the existing call sites)."""
    s = CPF_LABELLED.sub("CPF [omitido]", _ascii_digits(text(value)))
    s = CPF_FORMATTED.sub("[CPF omitido]", s)
    s = CPF_MASKED.sub(lambda m: "[CPF omitido]" if re.search(r"\d", m.group()) and re.search(r"[*xX•]", m.group())
                       else m.group(), s)
    s = CPF_GROUPED_ANY.sub(lambda m: "[CPF omitido]" if cpf_checksum(re.sub(r"\D", "", m.group())) else m.group(), s)
    s = CPF_BARE.sub(lambda m: "[nº omitido]" if cpf_checksum(m.group()) else m.group(), s)
    s = DOC_LABELLED.sub(lambda m: m.group(1) + " [omitido]" if len(re.sub(r"\D", "", m.group(2))) >= 5 else m.group(), s)
    s = PERSONAL_EMAIL.sub("[e-mail omitido]", s)
    s = MOBILE.sub("[telefone omitido]", s)
    s = BANK.sub("[dados bancários omitidos]", s)
    s = PIX.sub("chave PIX [omitida]", s)
    return _scrub_address(s)


def scrub_name(value) -> str:
    return text(scrub_cpf(CPF_IN_NAME.sub("", text(value))))


def sanitize_record(r: dict) -> dict:
    """Idempotent privacy pass over every free-text field of a stored record."""
    r = dict(r)
    for k in ("objeto", "info"):
        if r.get(k):
            r[k] = scrub_cpf(r[k])
    if r.get("fornecedor"):
        r["fornecedor"] = scrub_name(r["fornecedor"])
    if r.get("termos"):
        r["termos"] = [dict(t, **({"objeto": scrub_cpf(t["objeto"])} if t.get("objeto") else {}),
                            **({"fornecedor": scrub_name(t["fornecedor"])} if t.get("fornecedor") else {}))
                       for t in r["termos"]]
    if r.get("arquivos"):
        r["arquivos"] = [dict(a, titulo=scrub_cpf(a.get("titulo"))) for a in r["arquivos"]]
    return r


def day(value) -> str:
    value = str(value or "")
    return value[:10] if re.match(r"\d{4}-\d{2}-\d{2}", value) else ""


def money(value):
    if value is None or value == "":
        return None
    try:
        return round(float(value), 2)
    except (TypeError, ValueError):
        return None


def compact(record: dict) -> dict:
    """Drop empty values so the published JSON stays small."""
    return {k: v for k, v in record.items() if v not in (None, "", [], {})}


def public_supplier(x: dict, name_key="nomeRazaoSocialFornecedor", id_key="niFornecedor",
                    type_key="tipoPessoa"):
    """Return (name, cnpj) safe to publish.

    Companies (PJ) are shown with CNPJ. Foreign suppliers (PE) keep only the name.
    Individuals (PF) are never republished: neither name nor CPF.
    """
    kind = str(x.get(type_key) or "").upper()
    ni = digits(x.get(id_key))
    name = text(x.get(name_key))
    if kind == "PJ" or (not kind and len(ni) == 14):
        return scrub_name(name), ni if len(ni) == 14 else ""
    if kind == "PE":
        return scrub_name(name), ""
    if name or ni:
        return "Pessoa física (identificação omitida)", ""
    return "", ""


def parse_contract_id(ident: str):
    m = CONTRACT_ID.fullmatch(ident or "")
    if not m:
        raise ValueError(f"Identificador PNCP inesperado: {ident!r}")
    return m[1], int(m[2]), int(m[3])  # cnpj, sequencial, ano


def official_url(ident: str) -> str:
    cnpj, seq, year = parse_contract_id(ident)
    return f"https://pncp.gov.br/app/contratos/{cnpj}/{year}/{seq}"


def purchase_url(ident: str) -> str:
    m = PURCHASE_ID.fullmatch(ident or "")
    return f"https://pncp.gov.br/app/editais/{m[1]}/{m[3]}/{int(m[2])}" if m else ""


def normalize_contract(x: dict) -> dict:
    ident = x.get("numeroControlePNCP") or x.get("numeroControlePncp") or ""
    cnpj_org, _, _ = parse_contract_id(ident)
    org = x.get("orgaoEntidade") or {}
    unit = x.get("unidadeOrgao") or {}
    supplier, supplier_cnpj = public_supplier(x)
    updated = str(x.get("dataAtualizacao") or x.get("dataPublicacaoPncp") or "")
    purchase = str(x.get("numeroControlePncpCompra") or "")
    return compact(dict(
        id=ident,
        numero=text(x.get("numeroContratoEmpenho")),
        processo=text(x.get("processo")),
        orgao=text(org.get("razaoSocial")) or cnpj_org,
        orgao_cnpj=cnpj_org,
        unidade=text(unit.get("nomeUnidade")),
        municipio=text(unit.get("municipioNome")),
        fornecedor=supplier,
        cnpj=supplier_cnpj,
        objeto=scrub_cpf(x.get("objetoContrato")),
        info=scrub_cpf(x.get("informacaoComplementar")),
        categoria=text((x.get("categoriaProcesso") or {}).get("nome")),
        tipo=text((x.get("tipoContrato") or {}).get("nome")),
        valor_inicial=money(x.get("valorInicial")),
        valor_global=money(x.get("valorGlobal")),
        valor_parcela=money(x.get("valorParcela")),
        parcelas=x.get("numeroParcelas") if isinstance(x.get("numeroParcelas"), int) else None,
        assinatura=day(x.get("dataAssinatura")),
        inicio=day(x.get("dataVigenciaInicio")),
        fim=day(x.get("dataVigenciaFim")),
        publicacao=day(x.get("dataPublicacaoPncp")),
        atualizacao=updated,
        atualizacao_global=str(x.get("dataAtualizacaoGlobal") or updated),
        compra=purchase if PURCHASE_ID.fullmatch(purchase) else "",
        compra_url=purchase_url(purchase),
        url=official_url(ident),
    ))


def normalize_amendment(t: dict) -> dict:
    supplier, supplier_cnpj = public_supplier(t)
    flags = [label for key, label in (("qualificacaoAcrescimoSupressao", "valor"),
                                      ("qualificacaoVigencia", "prazo"),
                                      ("qualificacaoFornecedor", "fornecedor"),
                                      ("qualificacaoReajuste", "reajuste")) if t.get(key) is True]
    days = t.get("prazoAditadoDias")
    return compact(dict(
        numero=text(t.get("numeroTermoContrato")),
        tipo=text(t.get("tipoTermoContratoNome")) or "Termo",
        objeto=scrub_cpf(t.get("objetoTermoContrato") or t.get("informativoObservacao")),
        assinatura=day(t.get("dataAssinatura")),
        publicacao=day(t.get("dataPublicacaoPncp")),
        fim=day(t.get("dataVigenciaFim")),
        valor_global=money(t.get("valorGlobal")),
        valor_acrescido=money(t.get("valorAcrescido")),
        prazo_dias=days if isinstance(days, int) and days else None,
        altera=flags,
        fornecedor=supplier,
        cnpj=supplier_cnpj,
    ))


def normalize_file(a: dict) -> dict | None:
    url = str(a.get("url") or a.get("uri") or "")
    if not url.startswith("https://pncp.gov.br/"):
        return None
    return compact(dict(titulo=scrub_cpf(a.get("titulo")) or "Documento",
                        tipo=text(a.get("tipoDocumentoNome")),
                        data=day(a.get("dataPublicacaoPncp")),
                        url=url))


def as_list(payload):
    if payload is None:
        return []
    if isinstance(payload, dict):
        payload = payload.get("data") or []
    return payload if isinstance(payload, list) else []


def apply_details(record: dict, termos, arquivos, compra, when: str) -> dict:
    record = dict(record)
    record["termos"] = sorted((normalize_amendment(t) for t in as_list(termos)),
                              key=lambda t: (t.get("assinatura", ""), t.get("numero", "")))
    record["arquivos"] = [f for f in (normalize_file(a) for a in as_list(arquivos)) if f]
    if isinstance(compra, dict):
        record["modalidade"] = text(compra.get("modalidadeNome"))
        record["amparo"] = text((compra.get("amparoLegal") or {}).get("nome"))
        record["valor_homologado"] = money(compra.get("valorTotalHomologado"))
    record["detalhes_em"] = when
    record["detalhes_ref"] = record.get("atualizacao_global", "")
    return compact(record)


# --------------------------------------------------------------------------- collection

def windows(start: dt.date, end: dt.date, size: int = WINDOW_DAYS):
    while start <= end:
        stop = min(end, start + dt.timedelta(days=size - 1))
        yield start, stop
        start = stop + dt.timedelta(days=1)


def iter_pages(api: Api, params: dict, max_pages: int | None = None):
    page = 1
    while True:
        result = api.get(f"{API_CONSULTA}/contratos", dict(params, pagina=page, tamanhoPagina=PAGE_SIZE))
        if result is None:
            return
        if not isinstance(result.get("data"), list):
            raise ValueError("Resposta inesperada do PNCP (campo 'data' ausente).")
        yield result["data"]
        total = int(result.get("totalPaginas") or 1)
        if page >= total or (max_pages and page >= max_pages):
            return
        page += 1


MIN_SPLIT_DAYS = 10


def collect_window(api: Api, cnpj: str, a: dt.date, b: dt.date, rows: dict, stats: dict, failed: list):
    """Collect one publication window; on API failure split it in halves before giving up.

    Windows that still fail (or that cannot run because time is up or PNCP is down)
    are appended to `failed` and retried by the next run.
    """
    pending = {"cnpj": cnpj, "inicio": a.isoformat(), "fim": b.isoformat()}
    if api.out_of_time() or api.unavailable:
        failed.append(pending)
        return
    params = dict(dataInicial=a.strftime("%Y%m%d"), dataFinal=b.strftime("%Y%m%d"), cnpjOrgao=cnpj)
    try:
        for page in iter_pages(api, params):
            for x in page:
                try:
                    r = normalize_contract(x)
                except ValueError as exc:
                    stats["ignorados"] += 1
                    log("  ignorado:", exc)
                    continue
                if r["orgao_cnpj"] != cnpj:
                    stats["ignorados"] += 1
                    log(f"  ignorado: órgão {r['orgao_cnpj']} diferente do solicitado {cnpj}")
                    continue
                old = rows.get(r["id"])
                if not old or r.get("atualizacao", "") >= old.get("atualizacao", ""):
                    rows[r["id"]] = r
    except OutOfTime:
        failed.append(pending)
    except Exception as exc:
        if (b - a).days + 1 > MIN_SPLIT_DAYS and not api.unavailable:
            mid = a + (b - a) // 2
            log(f"  {cnpj} {a}..{b} falhou ({exc}); dividindo a janela")
            collect_window(api, cnpj, a, mid, rows, stats, failed)
            collect_window(api, cnpj, mid + dt.timedelta(days=1), b, rows, stats, failed)
        else:
            log(f"  {cnpj} {a}..{b} falhou ({exc}); fica para a próxima execução")
            failed.append(pending)


def collect_org(api: Api, cnpj: str, start: dt.date, end: dt.date, stats: dict, failed: list | None = None,
                window_days: int = WINDOW_DAYS) -> dict:
    rows = {}
    failed = [] if failed is None else failed
    for a, b in windows(start, end, window_days):
        collect_window(api, cnpj, a, b, rows, stats, failed)
        log(f"{cnpj} {a}..{b}: {len(rows)} contratos únicos até aqui")
    return rows



def run_plan(plan, orgs, api: Api, stats: dict, failed: list, window_days: int = WINDOW_DAYS, workers: int = 1,
             delay: float = 0.3, timeout: float = 30):
    """Collect every (cnpj, start, end) of the plan, in plan order.

    With workers > 1, each worker thread has its own client sharing the run's deadline; PNCP answers slowly
    (often 504 after a minute), so overlapping the waits is what makes a first load fit in one run.
    """
    def label(cnpj):
        o = orgs.get(cnpj)
        return o["nome"] if isinstance(o, dict) else o

    if workers <= 1:
        for cnpj, s, e in plan:
            log(f"== {cnpj} {label(cnpj)} {s}..{e}")
            yield collect_org(api, cnpj, s, e, stats, failed, window_days)
        return
    from concurrent.futures import ThreadPoolExecutor

    def one(item):
        cnpj, s, e = item
        client = Api(delay=delay, timeout=timeout, deadline=api.deadline)
        local_stats, local_failed = {"ignorados": 0}, []
        log(f"== {cnpj} {label(cnpj)} {s}..{e}")
        rows = collect_org(client, cnpj, s, e, local_stats, local_failed, window_days)
        return rows, local_stats, local_failed, client.unavailable

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for rows, local_stats, local_failed, unavailable in pool.map(one, plan):
            stats["ignorados"] += local_stats["ignorados"]
            failed.extend(local_failed)
            if unavailable:
                api.consecutive_failures = max(api.consecutive_failures, 4)  # 'unavailable' is derived from it
            yield rows

def is_sp_municipal_executive(x: dict) -> bool:
    org = x.get("orgaoEntidade") or {}
    unit = x.get("unidadeOrgao") or {}
    return (org.get("esferaId") == "M" and org.get("poderId") == "E"
            and str(unit.get("codigoIbge") or "") == IBGE_SAO_PAULO)


def discover_orgs(api: Api, days: list[dt.date], known: dict, max_pages: int) -> dict:
    """Scan nationwide publications on the given days and return new São Paulo municipal CNPJs."""
    found = {}
    for d in days:
        params = dict(dataInicial=d.strftime("%Y%m%d"), dataFinal=d.strftime("%Y%m%d"))
        pages = 0
        for page in iter_pages(api, params, max_pages=max_pages):
            pages += 1
            for x in page:
                if not is_sp_municipal_executive(x):
                    continue
                cnpj = digits((x.get("orgaoEntidade") or {}).get("cnpj"))
                if len(cnpj) == 14 and cnpj not in known and cnpj not in found:
                    found[cnpj] = {"nome": text((x.get("orgaoEntidade") or {}).get("razaoSocial")) or cnpj,
                                   "origem": f"descoberto automaticamente em publicações de {d.isoformat()}"}
        log(f"descoberta {d}: {pages} páginas lidas, {len(found)} CNPJs novos até aqui")
    return found


def merge(base: dict, fresh: dict) -> dict:
    """Merge freshly collected contracts into the existing base, keeping fetched details."""
    out = dict(base)
    for ident, new in fresh.items():
        old = out.get(ident)
        if old and old.get("atualizacao", "") > new.get("atualizacao", ""):
            continue
        merged = dict(new)
        if old:
            for key in DETAIL_FIELDS:
                if key in old:
                    merged[key] = old[key]
        out[ident] = merged
    return out


def needs_details(r: dict) -> bool:
    return r.get("detalhes_ref") != r.get("atualizacao_global") or "detalhes_em" not in r


ROTATION_DAYS = 30


def contract_end(r: dict) -> str:
    return max([r.get("fim") or ""] + [t.get("fim") or "" for t in r.get("termos") or []])


def stale_active(r: dict, today: dt.date) -> bool:
    """Running contracts are re-read every ROTATION_DAYS: amendments and corrections to contracts
    published long ago never reappear in the incremental publication-date window."""
    if "detalhes_em" not in r or contract_end(r) < today.isoformat():
        return False
    return (today - dt.date.fromisoformat(r["detalhes_em"])).days >= ROTATION_DAYS


PRIORITY_FILE = ROOT / "detalhes_prioritarios.json"
PRIORITY_GROUPS = ("lista", "vigente", "ano_atual", "ano_anterior", "dois_anos_antes", "demais")


def priority_ids(path: Path | None = None) -> set:
    try:
        doc = json.loads((path or PRIORITY_FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return set()
    return set(doc.get("ids") or [])


def plausible_value(r: dict) -> float:
    """valor_global for ordering; values the site treats as typing errors (see assets/app.js) count as 0."""
    v = r.get("valor_global")
    if not isinstance(v, (int, float)) or v < 0:
        return 0.0
    if v >= 1e11 or (v >= 1e10 and digits(r.get("processo")).startswith(str(int(v))[:10])):
        return 0.0
    return float(v)


def detail_group(r: dict, today: dt.date, focus=()) -> str:
    if r.get("id") in focus:
        return "lista"
    t = today.isoformat()
    if r.get("inicio") and r["inicio"] <= t <= contract_end(r):
        return "vigente"
    year = (r.get("publicacao") or "")[:4]
    for offset, name in enumerate(("ano_atual", "ano_anterior", "dois_anos_antes")):
        if year == str(today.year - offset):
            return name
    return "demais"


def detail_queue(records, today: dt.date, focus=()) -> list:
    """Records still without details, by priority (listed ids, in-force contracts, then publication year from
    the current one back) and, inside each group, by plausible contracted value; then running contracts due
    for a re-read. The order is deterministic, so an interrupted run resumes with the next records."""
    rank = {g: i for i, g in enumerate(PRIORITY_GROUPS)}
    never = sorted((r for r in records if needs_details(r)),
                   key=lambda r: (rank[detail_group(r, today, focus)], -plausible_value(r), r.get("id", "")))
    rotate = sorted((r for r in records if not needs_details(r) and stale_active(r, today)),
                    key=lambda r: r["detalhes_em"])
    return never + rotate


STOP_WINDOW, STOP_FAILURES = 50, 40  # stop the detail step when 40 of the last 50 records failed


def run_details(queue, merged: dict, api: Api, when: str, today: dt.date, focus=(), workers: int = 1,
                delay: float = 0.3, timeout: float = 30, fetch=None, clock=time.monotonic,
                gate: RateGate | None = None) -> dict:
    """Fetch details for the queue (in order) into merged; returns the run's measurements.

    With workers > 1 each worker has its own client sharing the deadline and one RateGate, like run_plan.
    The step stops by itself when most recent records fail (PNCP refusing or down): the breaker of a single
    client never trips under a rate limit, because some calls still get through."""
    import threading
    from collections import deque
    fetch = fetch or fetch_details
    lock = threading.Lock()
    items = iter(queue)
    recent = deque(maxlen=STOP_WINDOW)
    stop = threading.Event()
    gate = gate or RateGate()
    if getattr(api, "gate", "absent") is None:
        api.gate = gate
    m = {"fila_inicial": len(queue), "processados": 0, "com_sucesso": 0, "falhas": 0, "interrompidos": 0,
         "com_arquivos": 0, "arquivos": 0, "com_termos": 0, "termos": 0, "registro_alterado": 0,
         "por_prioridade": {}, "requisicoes": 0, "erros_por_tipo": {}, "parada": None}
    started = clock()

    def record_outcome(ok: bool):
        recent.append(ok)
        if len(recent) == STOP_WINDOW and recent.count(False) >= STOP_FAILURES and not stop.is_set():
            stop.set()
            m["parada"] = f"{recent.count(False)} dos últimos {STOP_WINDOW} registros falharam (PNCP recusando ou fora do ar)"
            log("detalhes interrompidos:", m["parada"])

    def work(client):
        while True:
            with lock:
                r = None if stop.is_set() else next(items, None)
            if r is None or client.out_of_time() or client.unavailable:
                return
            try:
                new = fetch(client, r, when)
            except OutOfTime:
                with lock:
                    m["interrompidos"] += 1
                return
            except Exception as exc:
                log(f"  detalhes indisponíveis para {r['id']}: {exc}")
                with lock:
                    m["processados"] += 1
                    m["falhas"] += 1
                    record_outcome(False)
                continue
            with lock:
                merged[r["id"]] = new
                m["processados"] += 1
                m["com_sucesso"] += 1
                record_outcome(True)
                g = detail_group(r, today, focus)
                m["por_prioridade"][g] = m["por_prioridade"].get(g, 0) + 1
                files, terms = len(new.get("arquivos") or []), len(new.get("termos") or [])
                m["com_arquivos"] += bool(files)
                m["arquivos"] += files
                m["com_termos"] += bool(terms)
                m["termos"] += terms
                if any(new.get(k) != r.get(k) for k in ("numero", "valor_global", "fim", "fornecedor", "objeto")):
                    m["registro_alterado"] += 1
                if m["processados"] % 100 == 0:
                    log(f"detalhes: {m['processados']}/{len(queue)}")

    if workers <= 1:
        requests_before, errors_before = api.requests, dict(getattr(api, "errors", {}))
        work(api)
        m["requisicoes"] = api.requests - requests_before
        m["erros_por_tipo"] = {k: v - errors_before.get(k, 0) for k, v in getattr(api, "errors", {}).items()
                               if v - errors_before.get(k, 0)}
    else:
        from concurrent.futures import ThreadPoolExecutor
        clients = [Api(delay=delay, timeout=timeout, deadline=api.deadline, gate=gate) for _ in range(workers)]
        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(work, clients))
        if any(c.unavailable for c in clients):
            api.consecutive_failures = max(api.consecutive_failures, 4)
        for c in clients:
            m["requisicoes"] += c.requests
            for k, v in c.errors.items():
                m["erros_por_tipo"][k] = m["erros_por_tipo"].get(k, 0) + v
    m["nao_processados"] = len(queue) - m["processados"]
    seconds = max(clock() - started, 1e-9)
    m["segundos"] = round(seconds, 1)
    m["por_minuto"] = round(m["processados"] * 60 / seconds, 1)
    m["concluidos_por_minuto"] = round(m["com_sucesso"] * 60 / seconds, 1)
    m["paralelo"] = max(workers, 1)
    m["pausas_429"] = gate.pauses
    m["segundos_em_pausa"] = round(gate.paused_seconds, 1)
    return m


def fetch_details(api: Api, record: dict, when: str) -> dict:
    cnpj, seq, year = parse_contract_id(record["id"])
    base = f"{API_PNCP}/orgaos/{cnpj}/contratos/{year}/{seq}"
    current = api.get(base)  # picks up rectifications of the contract record itself
    if isinstance(current, dict) and current.get("numeroControlePNCP") == record["id"]:
        try:
            record = {**record, **normalize_contract(current)}
        except ValueError:
            pass
    termos = api.get(f"{base}/termos")
    arquivos = api.get(f"{base}/arquivos")
    compra = None
    m = PURCHASE_ID.fullmatch(record.get("compra", ""))
    if m:
        compra = api.get(f"{API_CONSULTA}/orgaos/{m[1]}/compras/{m[3]}/{int(m[2])}")
    return apply_details(record, termos, arquivos, compra, when)


# --------------------------------------------------------------------------- outputs

def sort_records(records):
    return sorted(records, key=lambda r: (r.get("publicacao", ""), r.get("id", "")), reverse=True)


def safe_cell(value) -> str:
    """Neutralize spreadsheet formula injection."""
    s = "" if value is None else str(value)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


CSV_FIELDS = ["id", "numero", "processo", "orgao", "orgao_cnpj", "unidade", "orgao_atribuido",
              "orgao_atribuido_nome", "atribuicao", "repeticao_grupo", "repeticao_situacao",
              "repeticao_canonico", "repeticao_soma", "fornecedor", "cnpj",
              "objeto", "categoria", "tipo", "modalidade", "valor_inicial", "valor_global",
              "valor_empenhado_sof", "valor_liquidado_sof", "valor_pago_sof", "sof_consultado_em",
              "assinatura", "inicio", "fim", "publicacao", "compra", "url"]
SOF_CSV = {"valor_empenhado_sof": "empenhado", "valor_liquidado_sof": "liquidado",
           "valor_pago_sof": "pago", "sof_consultado_em": "em"}


def to_csv(records, org_names: dict | None = None) -> str:
    org_names = org_names or {}
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n", quoting=csv.QUOTE_ALL)
    w.writerow(CSV_FIELDS)
    for r in records:
        sof = r.get("sof") or {}
        found = sof and not sof.get("nao_encontrado")
        rep = r.get("repeticao") or {}
        names = {"orgao_atribuido_nome": org_names.get(r.get("orgao_atribuido")) or "",
                 "repeticao_grupo": rep.get("grupo", ""), "repeticao_situacao": rep.get("situacao", ""),
                 "repeticao_canonico": rep.get("canonico", ""),
                 # Only copies in a confirmed group stay out of the site's sums.
                 "repeticao_soma": "" if not rep else "nao" if rep.get("canonico") not in (None, r.get("id")) else "sim"}
        w.writerow([safe_cell((sof.get(SOF_CSV[k]) if found or k == "sof_consultado_em" else None)
                              if k in SOF_CSV else names[k] if k in names else r.get(k)) for k in CSV_FIELDS])
    return "﻿" + buf.getvalue()


def brl(v) -> str:
    if v is None:
        return "valor não informado"
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _rfc822(day_iso: str) -> str:
    if not day_iso:
        return ""
    return dt.datetime.fromisoformat(day_iso).replace(tzinfo=TZ_SP).strftime("%a, %d %b %Y 00:00:00 -0300")


def rss_feed(title: str, description: str, items: list, site_url: str, generated: dt.datetime) -> str:
    """items: dicts with title, link, guid, description, date (YYYY-MM-DD)."""
    body = []
    for it in items:
        pub = _rfc822(it.get("date", ""))
        body.append(
            "<item>"
            f"<title>{xml_escape(it['title'])}</title>"
            f"<link>{xml_escape(it['link'])}</link>"
            f"<guid isPermaLink=\"false\">{xml_escape(it['guid'])}</guid>"
            f"<description>{xml_escape(it['description'][:600])}</description>"
            + (f"<pubDate>{pub}</pubDate>" if pub else "")
            + "</item>")
    return ("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<rss version=\"2.0\"><channel>"
            f"<title>{xml_escape(title)}</title>"
            f"<link>{xml_escape(site_url)}</link>"
            f"<description>{xml_escape(description)}</description>"
            "<language>pt-BR</language>"
            f"<lastBuildDate>{generated.strftime('%a, %d %b %Y %H:%M:%S +0000')}</lastBuildDate>"
            + "".join(body) + "</channel></rss>\n")


def contract_link(site_url: str, ident: str) -> str:
    return site_url + "#/contrato/" + urllib.parse.quote(ident, safe="")


def contract_items(records, site_url: str, limit: int = 50) -> list:
    return [dict(title=f"{r.get('fornecedor') or 'Fornecedor não informado'} · {brl(r.get('valor_global'))}",
                 link=contract_link(site_url, r["id"]), guid=r["id"],
                 description=f"{r.get('orgao', '')}: {r.get('objeto', '')}", date=r.get("publicacao", ""))
            for r in records[:limit]]


def recent_amendments(records, limit: int = 50) -> list:
    """(contract, amendment) pairs ordered by the amendment's publication/signature date."""
    pairs = [(r, t) for r in records for t in r.get("termos") or []]
    pairs.sort(key=lambda p: (p[1].get("publicacao") or p[1].get("assinatura") or ""), reverse=True)
    return pairs[:limit]


def amendment_items(records, site_url: str, limit: int = 50) -> list:
    items = []
    for r, t in recent_amendments(records, limit):
        value = f" · valor global {brl(t.get('valor_global'))}" if t.get("valor_global") is not None else ""
        items.append(dict(
            title=f"{t.get('tipo', 'Termo')} {t.get('numero', '')} · {r.get('fornecedor') or 'Fornecedor não informado'}".strip(),
            link=contract_link(site_url, r["id"]), guid=f"{r['id']}#{t.get('numero', '')}",
            description=f"{r.get('orgao', '')}: {t.get('objeto') or r.get('objeto', '')}{value}",
            date=t.get("publicacao") or t.get("assinatura", "")))
    return items


def to_rss(records, site_url: str, generated: dt.datetime, limit: int = 50) -> str:
    return rss_feed("Fiscaliza SP · novos contratos publicados",
                    "Contratos da Prefeitura de São Paulo publicados no PNCP. Projeto independente e apartidário.",
                    contract_items(records, site_url, limit), site_url, generated)


def write_atomic(path: Path, content: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)


KEPT_META = ("detalhes_execucao",)


def write_outputs(out_dir: Path, records: list, orgs: dict, mode: str, period: dict,
                  site_url: str, errors: list, generated: dt.datetime | None = None,
                  pending_windows: list | None = None, sof_policy: list | None = None,
                  extra_meta: dict | None = None):
    generated = generated or dt.datetime.now(dt.timezone.utc)
    if sof_policy is None:
        status = sof_policy_status()
        approved, suspended = status["exibir"], status["suspenso"]
    else:
        approved, suspended = list(sof_policy), None
    records = sort_records([sanitize_record(r) for r in records])
    units_without_rule = atribuicao.apply(records, orgs)
    repeated = repeticoes.apply(records)
    repeated["candidatas_sem_revisao"] = len(repeticoes.candidates(records))
    for r in records:
        if r.get("sof"):
            r["sof"] = public_sof(r["sof"], approved)
    org_names = {c: (v.get("nome") if isinstance(v, dict) else str(v)) for c, v in orgs.items()}
    dataset = {
        "versao": 2,
        "modo": mode,
        "gerado_em": generated.isoformat(timespec="seconds"),
        "fonte": "Portal Nacional de Contratações Públicas (PNCP) · https://pncp.gov.br",
        "periodo": period,
        "orgaos": org_names,
        "total": len(records),
        "avisos": errors,
        "pagamentos_exibidos": approved,
        "pagamentos_suspensos": suspended,
        "registros": records,
    }
    per_org, per_body, by_rule = {}, {}, {}
    for r in records:
        per_org[r["orgao_cnpj"]] = per_org.get(r["orgao_cnpj"], 0) + 1
        per_body[r["orgao_atribuido"]] = per_body.get(r["orgao_atribuido"], 0) + 1
        by_rule[r["atribuicao"]] = by_rule.get(r["atribuicao"], 0) + 1
    meta = {
        "gerado_em": dataset["gerado_em"],
        "modo": mode,
        "periodo": period,
        "total": len(records),
        "orgaos_consultados": len(orgs),
        "contratos_por_orgao": per_org,  # by the CNPJ in the publication (what was consulted)
        "contratos_por_orgao_atribuido": per_body,  # by the purchasing unit (coletor/unidades.json)
        "atribuicao": by_rule,
        "unidades_sem_regra": units_without_rule,
        "publicacoes_repetidas": repeated,
        "detalhes_pendentes": sum(1 for r in records if needs_details(r)),
        "pagamentos_sof": {**sof_coverage(records, approved), "suspenso": suspended},
        "publicacao_mais_recente": records[0].get("publicacao") if records else None,
        "janelas_pendentes": pending_windows or [],
        "erros": errors,
        **{k: v for k, v in (extra_meta or {}).items() if v is not None},
    }
    if extra_meta is None:  # a later step (pagamentos.py) rewrites the outputs: keep the collector's measurements
        try:
            previous = json.loads((out_dir / "meta.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            previous = {}
        for k in KEPT_META:
            if k in previous:
                meta[k] = previous[k]
    write_atomic(out_dir / "contratos.json",
                 json.dumps(dataset, ensure_ascii=False, separators=(",", ":")))
    write_atomic(out_dir / "meta.json", json.dumps(meta, ensure_ascii=False, indent=2))
    write_atomic(out_dir / "contratos.csv", to_csv(records, org_names))
    write_atomic(out_dir / "novos.xml", to_rss(records, site_url, generated))
    write_atomic(out_dir / "aditivos.xml", rss_feed(
        "Fiscaliza SP · termos aditivos e apostilamentos recentes",
        "Alterações publicadas no PNCP em contratos da Prefeitura de São Paulo: prazo, valor, fornecedor e reajuste.",
        amendment_items(records, site_url), site_url, generated))
    by_org = {c: [] for c in orgs}  # every monitored body gets a feed, so a stale one is never left behind
    for r in records:
        by_org.setdefault(r["orgao_atribuido"], []).append(r)
    for cnpj, rows in by_org.items():
        write_atomic(out_dir / "rss" / f"{cnpj}.xml", rss_feed(
            f"Fiscaliza SP · {org_names.get(cnpj) or (rows[0].get('orgao') if rows else cnpj)}",
            "Novos contratos deste órgão publicados no PNCP.", contract_items(rows, site_url), site_url, generated))
    return meta


SOF_POLICY_FILE = Path(__file__).with_name("politica_sof.json")
SOF_MATCHER_VERSION = 4  # must equal pagamentos.SOF_VERSION (checked by a test)
SOF_DISPLAYABLE = ("forte", "forte_ressalva", "provavel")  # statuses that point to one chosen SOF record
SOF_CHOSEN_KEYS = ("principal", "aditamentos", "reajustes", "empenhado_total", "anulado", "empenhado",
                   "liquidado", "pago", "codigo", "numero", "modalidade", "evidencia")


SOF_MATCHER_FILE = Path(__file__).with_name("pagamentos.py")
SOF_RELEASES_FILE = Path(__file__).with_name("sof_liberacoes.json")


def matcher_fingerprint(path: Path | None = None) -> str:
    """SHA-256 of the matcher's source. Any edit, even a comment, suspends display until re-approved."""
    return hashlib.sha256((path or SOF_MATCHER_FILE).read_bytes()).hexdigest()


def sof_policy_status(path: Path | None = None, matcher: Path | None = None) -> dict:
    """{'pedido': statuses requested, 'exibir': statuses actually displayed, 'suspenso': reason or None}.

    Display fails closed: a request is honoured only with an approval block naming the matcher version in
    use, the SHA-256 of pagamentos.py as it is now and the ledger entry that approved it."""
    path = path or SOF_POLICY_FILE
    try:
        policy = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"pedido": [], "exibir": [], "suspenso": None}
    requested = list(policy.get("exibir") or [])
    bad = [s for s in requested if s not in SOF_DISPLAYABLE]
    if bad:
        raise ValueError(f"{path.name}: these statuses cannot be displayed: {bad}")
    if not requested:
        return {"pedido": [], "exibir": [], "suspenso": None}
    ap = policy.get("aprovacao") or {}
    if not all(ap.get(k) for k in ("versao_matcher", "sha256_pagamentos", "registro")):
        reason = "política sem bloco de aprovação completo (versão, SHA-256 e registro no VALIDACAO.md)"
    elif ap["versao_matcher"] != SOF_MATCHER_VERSION:
        reason = f"aprovação é da versão {ap['versao_matcher']} do cruzamento; em uso: {SOF_MATCHER_VERSION}"
    elif ap["sha256_pagamentos"] != matcher_fingerprint(matcher):
        reason = "o código do cruzamento mudou depois da aprovação"
    else:
        return {"pedido": requested, "exibir": requested, "suspenso": None}
    return {"pedido": requested, "exibir": [], "suspenso": reason}


def sof_display_policy(path: Path | None = None, matcher: Path | None = None) -> list:
    """Statuses whose amounts are displayed now (VALIDACAO.md). Missing file means nothing is approved."""
    return sof_policy_status(path, matcher)["exibir"]


def sof_releases(path: Path | None = None) -> dict:
    """Human releases of quarantined attributions: {(contract id, SOF code): entry}."""
    path = path or SOF_RELEASES_FILE
    try:
        entries = json.loads(path.read_text(encoding="utf-8")).get("liberacoes") or []
    except FileNotFoundError:
        return {}
    out = {}
    for e in entries:
        missing = [k for k in ("id", "codigo", "data", "revisor", "evidencia") if not e.get(k)]
        if missing:
            raise ValueError(f"{path.name}: release without {missing}: {e}")
        out[(e["id"], int(e["codigo"]))] = e
    return out


def public_sof(s, approved):
    """Amounts and the chosen record are published only for approved statuses of the current matcher version
    and never while the attribution is in quarantine; candidates lose their amounts."""
    if not isinstance(s, dict) or (s.get("status") in approved and s.get("v") == SOF_MATCHER_VERSION
                                   and not s.get("quarentena")):
        return s
    out = {k: v for k, v in s.items() if k not in SOF_CHOSEN_KEYS}
    if isinstance(out.get("candidatos"), list):
        out["candidatos"] = [{k: v for k, v in c.items() if k not in ("principal", "pago")}
                             for c in out["candidatos"] if isinstance(c, dict)]
    return out


def sof_coverage(records, approved=()) -> dict:
    """Counts by SOF match status; results of older matcher versions count as 'em_revisao'."""
    statuses = ("forte", "forte_ressalva", "provavel", "conflito", "ambiguo", "inconclusivo", "nao_encontrado", "empenho")
    out = {"consultados": 0, "em_revisao": 0, **{k: 0 for k in statuses}}
    for r in records:
        s = r.get("sof")
        if not s:
            continue
        out["consultados"] += 1
        key = s.get("status") if s.get("v") == SOF_MATCHER_VERSION and s.get("status") in statuses else "em_revisao"
        out[key] += 1
    out["em_quarentena"] = sum(1 for r in records if (r.get("sof") or {}).get("quarentena"))
    out["classes_exibidas"] = list(approved)
    out["exibidos"] = sum(1 for r in records if (s := r.get("sof")) and s.get("v") == SOF_MATCHER_VERSION
                          and s.get("status") in approved and not s.get("quarentena"))
    return out


def load_dataset(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        log("aviso: base existente ilegível; começando do zero")
        return {}


def build_from_sample(sample: dict) -> list:
    details = sample.get("detalhes") or {}
    when = sample.get("consultado_em", "")
    out = []
    for x in sample["contratos"]:
        r = normalize_contract(x)
        d = details.get(r["id"])
        if d:
            r = apply_details(r, d.get("termos"), d.get("arquivos"), d.get("compra"), when)
        out.append(r)
    return out


# --------------------------------------------------------------------------- main

def today_sp() -> dt.date:
    return dt.datetime.now(TZ_SP).date()


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Coleta contratos municipais de São Paulo no PNCP.")
    p.add_argument("--inicio", type=dt.date.fromisoformat, help="data inicial de publicação (AAAA-MM-DD)")
    p.add_argument("--fim", type=dt.date.fromisoformat, help="data final de publicação (padrão: hoje)")
    p.add_argument("--dias", type=int, default=45, help="janela da atualização incremental (padrão: 45)")
    p.add_argument("--substituir", action="store_true", help="ignora a base existente em vez de mesclar")
    p.add_argument("--amostra", action="store_true", help="gera a base a partir da amostra real incluída")
    p.add_argument("--max-detalhes", type=int, default=600,
                   help="máximo de contratos com aditivos/documentos buscados por execução (padrão: 600)")
    p.add_argument("--descobrir-dias", type=int, default=0,
                   help="varre N dias recentes de publicações nacionais para descobrir novos CNPJs municipais")
    p.add_argument("--max-paginas-descoberta", type=int, default=40)
    p.add_argument("--atraso", type=float, default=0.3, help="pausa entre requisições, em segundos")
    p.add_argument("--janela-dias", type=int, default=WINDOW_DAYS,
                   help="tamanho das janelas de publicação (janelas que falham são divididas ao meio)")
    p.add_argument("--timeout", type=float, default=30, help="tempo máximo de cada requisição, em segundos")
    p.add_argument("--paralelo", type=int, default=1, help="órgãos consultados ao mesmo tempo")
    p.add_argument("--somente-detalhes", action="store_true",
                   help="não consulta publicações novas: só a fila de detalhes da base existente")
    p.add_argument("--tempo-max", type=float, default=0,
                   help="minutos de trabalho antes de salvar e encerrar (0 = sem limite)")
    p.add_argument("--saida", type=Path, default=DATA_DIR)
    p.add_argument("--site-url", default=os.environ.get("FISCALIZA_SITE_URL", DEFAULT_SITE_URL))
    return p.parse_args(argv)


def main(argv=None, api: Api | None = None) -> int:
    a = parse_args(argv)
    site_url = a.site_url if a.site_url.endswith("/") else a.site_url + "/"
    orgs = json.loads(ORGAOS_FILE.read_text(encoding="utf-8"))
    bad = [c for c in orgs if not re.fullmatch(r"\d{14}", c)]
    if bad:
        raise SystemExit(f"CNPJs inválidos em orgaos.json: {bad}")

    if a.amostra:
        sample = json.loads(SAMPLE_FILE.read_text(encoding="utf-8"))
        records = build_from_sample(sample)
        meta = write_outputs(a.saida, records, orgs, "amostra",
                             {"inicio": None, "fim": sample.get("consultado_em")}, site_url, [])
        log(f"Base de amostra gerada: {meta['total']} contratos em {a.saida}")
        return 0

    injected = api is not None
    api = api or Api(delay=a.atraso, timeout=a.timeout)
    if a.tempo_max > 0 and api.deadline is None:
        api.deadline = api.clock() + a.tempo_max * 60
    if a.somente_detalhes:
        return details_only(a, api, orgs, site_url, injected)
    end = a.fim or today_sp()
    existing = {} if a.substituir else load_dataset(a.saida / "contratos.json")
    base = {} if existing.get("modo") != "pncp" else {r["id"]: r for r in existing.get("registros", [])}
    if a.inicio:
        start = a.inicio
    elif not base:
        start = BACKFILL_START
        log("Base vazia ou de amostra: coleta completa desde", start)
    else:
        start = end - dt.timedelta(days=a.dias)
    if start > end:
        raise SystemExit("Data inicial posterior à final.")

    errors = []
    covered = {r.get("orgao_cnpj") for r in base.values()}
    previous_meta = load_dataset(a.saida / "meta.json") if base else {}
    pending_windows = []
    for w in previous_meta.get("janelas_pendentes") or []:
        try:
            ws, we = dt.date.fromisoformat(w["inicio"]), dt.date.fromisoformat(w["fim"])
        except (KeyError, TypeError, ValueError):
            continue
        if w.get("cnpj") in orgs and ws < start:
            pending_windows.append((w["cnpj"], ws, we))
    pending_end = {}  # orgs whose pending windows cover their whole history, contiguously from BACKFILL_START
    by_org = {}
    for cnpj, ws, we in pending_windows:
        by_org.setdefault(cnpj, []).append((ws, we))
    for cnpj, spans in by_org.items():
        spans.sort()
        reach = spans[0][0] <= BACKFILL_START and spans[0][1]
        for ws, we in spans[1:]:
            if not reach or ws > reach + dt.timedelta(days=1):
                reach = None
                break
            reach = max(reach, we)
        if reach:
            pending_end[cnpj] = reach
    plan = []  # (cnpj, start, end)
    for cnpj in orgs:
        if base and not a.inicio and cnpj not in covered and cnpj in pending_end:
            # An interrupted first load: its pending windows already cover the history, so only the days
            # after them are new (avoids fetching the whole history twice).
            if pending_end[cnpj] < end:
                plan.append((cnpj, pending_end[cnpj] + dt.timedelta(days=1), end))
            continue
        org_start = start if (not base or cnpj in covered or a.inicio) else BACKFILL_START
        if org_start != start:
            log(f"{cnpj} sem contratos na base: carga completa desde {org_start}")
        plan.append((cnpj, org_start, end))
    for cnpj, ws, we in pending_windows:
        plan.append((cnpj, ws, we))
        log(f"repetindo janela pendente {cnpj} {ws}..{we}")

    if a.descobrir_dias > 0:
        days, d = [], end
        while len(days) < a.descobrir_dias:
            d -= dt.timedelta(days=1)
            if d.weekday() < 5:  # publications concentrate on business days
                days.append(d)
        try:
            new_orgs = discover_orgs(api, days, orgs, a.max_paginas_descoberta)
        except Exception as exc:  # discovery is best-effort
            new_orgs = {}
            errors.append(f"descoberta de órgãos: {exc}")
            log("aviso: descoberta falhou:", exc)
        if new_orgs:
            orgs.update(new_orgs)
            write_atomic(ORGAOS_FILE, json.dumps(orgs, ensure_ascii=False, indent=2) + "\n")
            for cnpj, info in new_orgs.items():
                log(f"novo órgão municipal: {cnpj} {info['nome']}")
                plan.append((cnpj, BACKFILL_START, end))

    fresh = {}
    stats = {"ignorados": 0}
    failed: list = []
    for rows in run_plan(plan, orgs, api, stats, failed, a.janela_dias, workers=1 if injected else a.paralelo,
                         delay=a.atraso, timeout=a.timeout):
        for r in rows.values():
            old = fresh.get(r["id"])
            if not old or r.get("atualizacao", "") >= old.get("atualizacao", ""):
                fresh[r["id"]] = r
    if not fresh and failed and len({w["cnpj"] for w in failed}) >= len(orgs):
        # PNCP outage: keep the base untouched, queue the windows and tell the site visitors.
        log("Nenhuma consulta funcionou (PNCP provavelmente fora do ar); base mantida e janelas pendentes registradas.")
    if api.unavailable:
        errors.append("PNCP instável: coleta interrompida; o restante fica para a próxima execução")
        api.consecutive_failures = 0  # give the detail step a fresh chance
    if failed:
        errors.append(f"{len(failed)} janela(s) de publicação pendentes; serão repetidas na próxima execução")

    merged = merge(base, fresh)
    focus = priority_ids()
    pending = detail_queue(merged.values(), today_sp(), focus)[: max(a.max_detalhes, 0)]
    when = today_sp().isoformat()
    detail_run = run_details(pending, merged, api, when, today_sp(), focus,
                             workers=1 if injected else a.paralelo, delay=a.atraso, timeout=a.timeout)
    detail_run["em"] = when
    log("detalhes:", json.dumps(detail_run, ensure_ascii=False))

    previous_start = (existing.get("periodo") or {}).get("inicio") if base else None
    period = {"inicio": min(filter(None, [previous_start, start.isoformat()])), "fim": end.isoformat()}
    if stats["ignorados"]:
        errors.append(f"{stats['ignorados']} registros ignorados por identificador ou órgão inesperado")
    meta = write_outputs(a.saida, list(merged.values()), orgs, "pncp", period, site_url, errors,
                         pending_windows=failed, extra_meta={"detalhes_execucao": detail_run})
    log(f"Concluído: {meta['total']} contratos, {meta['detalhes_pendentes']} com detalhes pendentes, "
        f"{api.requests} requisições, {len(errors)} avisos.")
    return 0


def details_only(a, api: Api, orgs: dict, site_url: str, injected: bool) -> int:
    """Work through the detail queue of the existing base without consulting new publications.

    The publication coverage does not move, so the period, the pending windows and the base date
    (gerado_em, shown as 'Base atualizada em') stay as they were; only details change."""
    existing = load_dataset(a.saida / "contratos.json")
    if existing.get("modo") != "pncp" or not existing.get("registros"):
        raise SystemExit("--somente-detalhes precisa de uma base do PNCP já coletada.")
    previous_meta = load_dataset(a.saida / "meta.json")
    merged = {r["id"]: r for r in existing["registros"]}
    focus = priority_ids()
    today = today_sp()
    pending = detail_queue(merged.values(), today, focus)[: max(a.max_detalhes, 0)]
    detail_run = run_details(pending, merged, api, today.isoformat(), today, focus,
                             workers=1 if injected else a.paralelo, delay=a.atraso, timeout=a.timeout)
    detail_run.update({"em": today.isoformat(), "modo": "somente_detalhes"})
    log("detalhes:", json.dumps(detail_run, ensure_ascii=False))
    errors = list(previous_meta.get("erros") or [])
    if api.unavailable:
        errors.append("PNCP instável: detalhes interrompidos; o restante fica para a próxima execução")
    try:
        generated = dt.datetime.fromisoformat(existing["gerado_em"])
    except (KeyError, TypeError, ValueError):
        generated = None
    meta = write_outputs(a.saida, list(merged.values()), orgs, "pncp", existing.get("periodo") or {}, site_url,
                         errors, generated=generated, pending_windows=previous_meta.get("janelas_pendentes") or [],
                         extra_meta={"detalhes_execucao": detail_run})
    log(f"Concluído (só detalhes): {detail_run['com_sucesso']} registros detalhados, "
        f"{meta['detalhes_pendentes']} ainda pendentes, {api.requests} requisições.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
