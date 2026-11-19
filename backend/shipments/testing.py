"""Shared test base. Clears the rate-limit counters before every test, and uses a fast password hasher
so tests that create many users run quickly. Production hashing is not changed."""
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APITestCase


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class BaseAPITestCase(APITestCase):
    def _pre_setup(self):
        super()._pre_setup()
        cache.clear()


def settle_invoice(invoice, admin):
    """Record a bank transfer for the full balance and verify it, the way a customer and an administrator would."""
    import uuid
    from django.utils import timezone
    from .payment_services import submit_bank_payment, verify_payment
    p = submit_bank_payment(invoice.pk, invoice.customer, invoice.balance_due, 'TST' + uuid.uuid4().hex[:12].upper(),
                            timezone.localtime(invoice.issued_at).date())
    return verify_payment(p.pk, admin)
