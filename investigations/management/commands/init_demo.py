"""One-step local demo: create a demo user (password from DEMO_PASSWORD, default "demo") and load the synthetic case.
Refuses to run when DEBUG is off unless --force is given, so it cannot create weak accounts in production by accident."""
import os

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Create a local demo user and load the synthetic demo case"

    def add_arguments(self, p):
        p.add_argument("--username", default="demo")
        p.add_argument("--force", action="store_true", help="allow when DEBUG is off")

    def handle(self, username, force, **o):
        if not settings.DEBUG and not force:
            raise CommandError("init_demo is for local evaluation only (DEBUG=1); use --force to override.")
        user, new = User.objects.get_or_create(username=username)
        if new:
            user.set_password(os.environ.get("DEMO_PASSWORD", "demo"))
            user.save()
            self.stdout.write(f"User '{username}' created.")
        call_command("load_demo", username, stdout=self.stdout)
