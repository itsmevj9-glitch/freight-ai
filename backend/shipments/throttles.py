"""Rate limits that stop one account or address from flooding the system.
The rates are set here, so no change to settings.py is needed. Counts live in Django's cache."""
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle


class LoginThrottle(AnonRateThrottle):          # slows down password guessing
    scope = 'login'
    rate = '10/min'


class RegisterThrottle(AnonRateThrottle):
    scope = 'register'
    rate = '20/hour'


class MessageThrottle(UserRateThrottle):        # chat messages and new conversations
    scope = 'messages'
    rate = '40/min'


class BookingThrottle(UserRateThrottle):
    scope = 'bookings'
    rate = '30/hour'


class PaymentThrottle(UserRateThrottle):        # reporting or starting payments
    scope = 'payments'
    rate = '30/hour'
