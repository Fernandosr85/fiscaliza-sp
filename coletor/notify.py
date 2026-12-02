#!/usr/bin/env python3
"""Post newly published contracts and amendments to a Telegram channel.

Compares the dataset before and after a collection run. Only items published in
the last --dias days are announced, so a backfill of a newly discovered agency
does not flood the channel. Does nothing when TELEGRAM_BOT_TOKEN or
TELEGRAM_CHAT_ID are not set. Network errors never fail the workflow.

    python coletor/notify.py --antes /tmp/antes.json --depois data/contratos.json
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from collect import DEFAULT_SITE_URL, TZ_SP, brl, contract_link  # noqa: E402

MAX_MESSAGES = 15


def load_records(path: Path) -> list:
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("registros", [])
    except (OSError, ValueError):
        return []


def short(text: str, n: int = 220) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1].rsplit(" ", 1)[0] + "…"


def select_news(before: list, after: list, since: str):
    """Return (new_contracts, new_amendments) published on or after `since` (YYYY-MM-DD)."""
    old_ids = {r["id"] for r in before}
    old_terms = {(r["id"], t.get("numero")) for r in before for t in r.get("termos") or []}
    contracts = [r for r in after if r["id"] not in old_ids and r.get("publicacao", "") >= since]
    amendments = [(r, t) for r in after for t in r.get("termos") or []
                  if (r["id"], t.get("numero")) not in old_terms
                  and (t.get("publicacao") or t.get("assinatura") or "") >= since]
    contracts.sort(key=lambda r: r.get("valor_global") or 0, reverse=True)
    amendments.sort(key=lambda p: p[1].get("valor_global") or 0, reverse=True)
    return contracts, amendments


def contract_message(r: dict, orgs: dict, site_url: str) -> str:
    e = html.escape
    org = orgs.get(r.get("orgao_cnpj")) or r.get("orgao", "")
    return (f"🆕 <b>Novo contrato</b> · {e(org)}\n"
            f"{e(short(r.get('objeto')))}\n"
            f"💰 {e(brl(r.get('valor_global')))} · {e(r.get('fornecedor') or 'Fornecedor não informado')}\n"
            f"🔗 {e(contract_link(site_url, r['id']))}")


def amendment_message(r: dict, t: dict, orgs: dict, site_url: str) -> str:
    e = html.escape
    org = orgs.get(r.get("orgao_cnpj")) or r.get("orgao", "")
    value = f"\n💰 Valor global no termo: {e(brl(t.get('valor_global')))}" if t.get("valor_global") is not None else ""
    return (f"✏️ <b>{e(t.get('tipo') or 'Termo')} {e(t.get('numero') or '')}</b> · {e(org)}\n"
            f"{e(short(t.get('objeto') or r.get('objeto')))}\n"
            f"Contrato com {e(r.get('fornecedor') or 'fornecedor não informado')}{value}\n"
            f"🔗 {e(contract_link(site_url, r['id']))}")


def build_messages(contracts: list, amendments: list, orgs: dict, site_url: str) -> list:
    msgs = [contract_message(r, orgs, site_url) for r in contracts]
    msgs += [amendment_message(r, t, orgs, site_url) for r, t in amendments]
    if len(msgs) > MAX_MESSAGES:
        extra = len(msgs) - (MAX_MESSAGES - 1)
        msgs = msgs[: MAX_MESSAGES - 1] + [
            f"… e mais {extra} publicações nesta atualização. Veja todas em {html.escape(site_url)}#/novidades"]
    return msgs


def send(token: str, chat_id: str, text: str, opener=urllib.request.urlopen) -> bool:
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                                   "disable_web_page_preview": "true"}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data)
    try:
        with opener(req, timeout=30) as resp:
            return resp.status == 200
    except (urllib.error.URLError, OSError) as exc:
        print("aviso: falha ao enviar mensagem ao Telegram:", getattr(exc, "code", exc))
        return False


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Publica novidades do Fiscaliza SP no Telegram.")
    p.add_argument("--antes", type=Path, required=True)
    p.add_argument("--depois", type=Path, required=True)
    p.add_argument("--dias", type=int, default=7, help="só anuncia publicações destes últimos dias")
    p.add_argument("--simular", action="store_true", help="mostra as mensagens sem enviar")
    a = p.parse_args(argv)

    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN", ""), os.environ.get("TELEGRAM_CHAT_ID", "")
    if not a.simular and not (token and chat):
        print("Telegram não configurado (TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID); nada a enviar.")
        return 0
    site_url = os.environ.get("FISCALIZA_SITE_URL", DEFAULT_SITE_URL)
    site_url = site_url if site_url.endswith("/") else site_url + "/"
    after_doc = json.loads(a.depois.read_text(encoding="utf-8"))
    since = (dt.datetime.now(TZ_SP).date() - dt.timedelta(days=a.dias)).isoformat()
    contracts, amendments = select_news(load_records(a.antes), after_doc.get("registros", []), since)
    msgs = build_messages(contracts, amendments, after_doc.get("orgaos", {}), site_url)
    print(f"{len(contracts)} contratos novos, {len(amendments)} termos novos, {len(msgs)} mensagens.")
    for m in msgs:
        if a.simular:
            print("---\n" + m)
            continue
        send(token, chat, m)
        time.sleep(3)  # Telegram allows ~20 messages/minute per channel
    return 0


if __name__ == "__main__":
    sys.exit(main())
