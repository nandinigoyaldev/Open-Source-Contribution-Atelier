"""
Build the persisted query allowlist from a folder of .graphql documents.
"""

import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.graphql_gateway.persisted_queries import DEFAULT_MANIFEST, build_manifest


class Command(BaseCommand):
    help = "Write the persisted query manifest (id -> document) from .graphql files"

    def add_arguments(self, parser):
        parser.add_argument("source", help="Directory searched for *.graphql files")
        parser.add_argument(
            "--output",
            default=getattr(
                settings, "GRAPHQL_PERSISTED_QUERIES_FILE", DEFAULT_MANIFEST
            ),
            help="Manifest path (default: GRAPHQL_PERSISTED_QUERIES_FILE)",
        )

    def handle(self, *args, **options):
        source = Path(options["source"])
        if not source.is_dir():
            raise CommandError(f"{source} is not a directory")
        documents = {
            str(path): path.read_text(encoding="utf-8").strip()
            for path in sorted(source.rglob("*.graphql"))
        }
        documents = {k: v for k, v in documents.items() if v}
        if not documents:
            raise CommandError(f"No .graphql documents found in {source}")
        manifest = build_manifest(documents)
        output = Path(options["output"])
        output.write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        self.stdout.write(f"Wrote {len(manifest)} persisted queries to {output}")
