import json
import sys

from django.core.management.base import BaseCommand

from .backup_manifest import manifest


class Command(BaseCommand):
    help = "Compare the restored database with the manifest recorded at backup time. Exit code 1 on any mismatch."

    def add_arguments(self, p):
        p.add_argument("--manifest", dest="manifest_file", required=True)

    def handle(self, *a, manifest_file: str, **kw):
        with open(manifest_file) as f:
            want = json.load(f)
        got = manifest()
        bad = {k: (want.get(k), got.get(k)) for k in set(want) | set(got) if want.get(k) != got.get(k)}
        if got["audit_chain_first_broken_id"] is not None or got["approved_sheets_without_snapshot"]:
            bad["integrity"] = got
        self.stdout.write(json.dumps({"ok": not bad, "mismatches": bad}, sort_keys=True))
        if bad:
            sys.exit(1)

