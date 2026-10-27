
from django.core.management.base import BaseCommand
from shipments.services import check_overdue


class Command(BaseCommand):
    help = "Flag overdue milestones and create notifications"

    def handle(self, *args, **options):
        self.stdout.write(f"{check_overdue()} overdue milestone(s) flagged")
