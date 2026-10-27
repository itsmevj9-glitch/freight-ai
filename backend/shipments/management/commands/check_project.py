"""Project health check. Run:  python manage.py check_project   (add --fix to repair safe problems)"""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.db.models import Count

from shipments.models import Milestone, Shipment


class Command(BaseCommand):
    help = (
        "Check authentication, roles, data relationships, migrations and the ML model"
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--fix", action="store_true", help="Repair problems that are safe to repair"
        )

    def row(self, level, text):
        tag = {
            "ok": self.style.SUCCESS("PASS"),
            "warn": self.style.WARNING("WARN"),
            "fail": self.style.ERROR("FAIL"),
        }[level]
        self.stdout.write(f"  [{tag}] {text}")
        self.counts[level] += 1

    def handle(self, *args, fix=False, **opts):
        self.counts = {"ok": 0, "warn": 0, "fail": 0}
        User = get_user_model()

        self.stdout.write("\nMigrations")
        executor = MigrationExecutor(connection)
        pending = executor.migration_plan(executor.loader.graph.leaf_nodes())
        if pending:
            self.row(
                "fail",
                f"{len(pending)} unapplied migration(s). Run: python manage.py makemigrations "
                "then python manage.py migrate, and run this check again.",
            )
            return
        self.row("ok", "All migrations are applied")

        self.stdout.write("\nAuthentication and roles")
        if settings.AUTH_USER_MODEL == "accounts.User":
            self.row("ok", "AUTH_USER_MODEL is accounts.User")
        else:
            self.row(
                "fail",
                f"AUTH_USER_MODEL is {settings.AUTH_USER_MODEL}, expected accounts.User",
            )
        by_role = dict(User.objects.values_list("role").annotate(n=Count("id")))
        self.row("ok", f'Users by role: {by_role or "none yet"}')
        if not by_role.get("admin"):
            self.row(
                "fail",
                "No user has role 'admin'. Set it in Django admin > Users > Role.",
            )
        odd = User.objects.exclude(role__in=["customer", "admin"]).count()
        if odd:
            self.row("fail", f"{odd} user(s) have an unknown role value")
        supers = (
            User.objects.filter(is_superuser=True)
            .exclude(role="admin")
            .values_list("username", flat=True)
        )
        if supers:
            self.row("warn", f"Superuser(s) without admin role: {', '.join(supers)}")
        lifetime = getattr(settings, "SIMPLE_JWT", {}).get("ACCESS_TOKEN_LIFETIME")
        self.row(
            "ok" if lifetime and lifetime.total_seconds() >= 3600 else "warn",
            f'JWT access token lifetime: {lifetime or "default (5 minutes)"}',
        )

        self.stdout.write("\nShipment data")
        total = Shipment.objects.count()
        self.row("ok", f"{total} shipment(s), {Milestone.objects.count()} milestone(s)")

        no_ref = Shipment.objects.filter(shipment_id__isnull=True)
        if no_ref.exists():
            self.row("fail", f"{no_ref.count()} shipment(s) have no shipment ID")
            if fix:
                for s in no_ref:
                    s.shipment_id = f"FRT-{s.created_at.year}-{s.pk:05d}"
                    s.save(update_fields=["shipment_id"])
                self.row("ok", "Shipment IDs generated")
        else:
            self.row("ok", "Every shipment has an ID")

        bare = Shipment.objects.annotate(n=Count("milestones")).filter(n=0)
        self.row(
            "ok" if not bare.exists() else "fail",
            (
                "Every shipment has milestones"
                if not bare.exists()
                else f"{bare.count()} shipment(s) have no milestones (created outside the API?)"
            ),
        )

        stuck = Milestone.objects.filter(name="booked", actual_at__isnull=True)
        if stuck.exists():
            self.row(
                "fail",
                f"{stuck.count()} 'Booked' milestone(s) are not completed, so they show as overdue",
            )
            if fix:
                for m in stuck.select_related("shipment"):
                    m.actual_at = m.shipment.created_at
                    m.save(update_fields=["actual_at"])
                self.row("ok", "'Booked' milestones marked complete")
        else:
            self.row("ok", "No 'Booked' milestone is stuck as overdue")

        wrong = Shipment.objects.filter(status="delivered").exclude(
            milestones__name="delivered", milestones__actual_at__isnull=False
        )
        self.row(
            "ok" if not wrong.exists() else "warn",
            (
                "Delivered shipments all have a completed Delivered milestone"
                if not wrong.exists()
                else f"{wrong.count()} delivered shipment(s) lack a completed Delivered milestone"
            ),
        )

        self.stdout.write("\nMachine-learning model")
        try:
            from shipments.ml.predictor import MODEL_PATH, load_model

            if not MODEL_PATH.exists():
                self.row(
                    "warn",
                    f"No trained model at {MODEL_PATH}. Run: python -m shipments.ml.train_model",
                )
            else:
                bundle = load_model()
                self.row(
                    "ok",
                    f"Model loads: {bundle['name']} ({len(bundle['features'])} features)",
                )
        except Exception as e:
            self.row("fail", f"Model failed to load: {e}")

        c = self.counts
        self.stdout.write(
            f"\n{c['ok']} passed, {c['warn']} warning(s), {c['fail']} failure(s)\n"
        )
