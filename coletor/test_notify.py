"""Tests for the Telegram notifier (no network)."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect  # noqa: E402
import notify  # noqa: E402

SAMPLE = json.loads(collect.SAMPLE_FILE.read_text(encoding="utf-8"))
RECORDS = collect.build_from_sample(SAMPLE)


class NotifyTests(unittest.TestCase):
    def test_only_new_and_recent_items(self):
        before = [r for r in RECORDS if r["id"] != "13864377000130-2-001040/2026"]
        contracts, amendments = notify.select_news(before, RECORDS, since="2026-09-01")
        self.assertEqual([r["id"] for r in contracts], ["13864377000130-2-001040/2026"])
        self.assertEqual(amendments, [])
        contracts, _ = notify.select_news(before, RECORDS, since="2026-11-01")  # published 2026-10-01: too old
        self.assertEqual(contracts, [])

    def test_new_amendment_detected(self):
        before = json.loads(json.dumps(RECORDS))
        before[0]["termos"] = before[0]["termos"][:1]
        _, amendments = notify.select_news(before, RECORDS, since="2026-01-01")
        self.assertEqual([t["numero"] for _, t in amendments], ["00001/2026"])

    def test_messages_are_escaped_and_capped(self):
        evil = dict(RECORDS[1], objeto="<script>x</script> & co", fornecedor="A&B <Ltda>")
        msg = notify.contract_message(evil, {}, collect.DEFAULT_SITE_URL)
        self.assertNotIn("<script>", msg)
        self.assertIn("&lt;script&gt;", msg)
        self.assertIn("A&amp;B", msg)
        many = [dict(RECORDS[1], id=f"46395000000139-2-{i:06d}/2025") for i in range(40)]
        msgs = notify.build_messages(many, [], {}, collect.DEFAULT_SITE_URL)
        self.assertEqual(len(msgs), notify.MAX_MESSAGES)
        self.assertIn("e mais 26", msgs[-1])

    def test_without_secrets_does_nothing(self):
        import os
        os.environ.pop("TELEGRAM_BOT_TOKEN", None)
        self.assertEqual(notify.main(["--antes", "x.json", "--depois", "y.json"]), 0)


if __name__ == "__main__":
    unittest.main()
