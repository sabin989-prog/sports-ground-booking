from django.core.management.base import BaseCommand

from payments.services import expire_unpaid_bookings


class Command(BaseCommand):
    help = "Cancel pending bookings that were never paid within the hold time."

    def handle(self, *args, **options):
        self.stdout.write(f"Expired {expire_unpaid_bookings()} booking(s).")