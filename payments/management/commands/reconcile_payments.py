from django.core.management.base import BaseCommand
from payments.services import verify_open_payments


class Command(BaseCommand):
    help = "Ask Khalti for the real status of unfinished payments."

    def add_arguments(self, parser):
        parser.add_argument("--hours", type=int, default=48)

    def handle(self, *args, **options):
        checked, errors = verify_open_payments(options["hours"])
        self.stdout.write(f"Checked {checked} payment(s), {errors} error(s).")