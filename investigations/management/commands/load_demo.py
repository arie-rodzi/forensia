"""Create a demo case from the synthetic documents in samples/."""
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand

from investigations.ingest import ingest
from investigations.models import Case


class Command(BaseCommand):
    help = "Create the demo case (synthetic statements, police reports and a transfer list) for a user"

    def add_arguments(self, p):
        p.add_argument("username")

    def handle(self, username, **o):
        user = User.objects.get(username=username)
        case, new = Case.objects.get_or_create(
            name="Demo: synthetic forensic accounting case", owner=user,
            defaults={"reference": "FS-DEMO-01", "description": "Synthetic documents only — all names, accounts and reports are fictitious."})
        if not new:
            self.stdout.write("Demo case already exists.")
            return
        folder = Path(settings.BASE_DIR) / "samples"
        files = sorted(folder.glob("*.pdf")) + sorted(folder.glob("*.docx")) + sorted(folder.glob("*.csv"))
        for f in files:
            ingest(case, SimpleUploadedFile(f.name, f.read_bytes()), user)
        self.stdout.write(f"Demo case #{case.pk}: {case.documents.count()} documents.")
