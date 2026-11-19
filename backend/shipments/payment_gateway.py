"""The payment gateway boundary.

A real gateway (Razorpay, PayU, Cashfree and so on) does three things we depend on:
  1. creates an order for an exact amount,
  2. takes the money on its own hosted page (so we never see or store card numbers),
  3. tells our server the result with a SIGNED message (a webhook).

We never trust the customer's browser to say "I paid". Only a correctly signed message counts.
The SimulatedGateway below is a stand-in for demonstrations: it moves no real money.
To go live, add a class with the same methods for your gateway, return it from get_gateway(),
and set PAYMENT_GATEWAY to its name."""
import hashlib
import hmac
import json
import uuid

from django.conf import settings

SIGNATURE_HEADER = 'X-Payment-Signature'


DECLINE_MESSAGES = {'card_declined': 'The (simulated) bank declined the card.',
                    'insufficient_funds': 'The (simulated) card has insufficient funds.'}


class SimulatedGateway:
    name = 'simulated'
    label = 'Demo gateway (no real money)'

    def _key(self):
        return hashlib.sha256((settings.SECRET_KEY + ':payment-gateway').encode()).digest()

    def sign(self, body: bytes) -> str:
        return hmac.new(self._key(), body, hashlib.sha256).hexdigest()

    def verify(self, body: bytes, signature: str) -> bool:
        return hmac.compare_digest(self.sign(body), signature or '')          # constant time, avoids timing leaks

    def create_order(self, amount, currency='INR') -> str:
        return f'order_{uuid.uuid4().hex[:18]}'

    def build_event(self, payment, outcome, reason='card_declined'):
        """What the gateway would send us. Returns (raw body, signature)."""
        paid = outcome == 'success'
        event = {'event_id': f'evt_{uuid.uuid4().hex}', 'type': 'payment.captured' if paid else 'payment.failed',
                 'order_id': payment.gateway_order_id, 'payment_id': f'pay_{uuid.uuid4().hex[:14]}',
                 'amount': str(payment.claimed_amount), 'currency': 'INR',
                 'error': '' if paid else DECLINE_MESSAGES.get(reason, DECLINE_MESSAGES['card_declined'])}
        body = json.dumps(event, sort_keys=True).encode()
        return body, self.sign(body)


def get_gateway():
    """The active gateway, or None when online payment is switched off.

    The demo gateway runs only in development (DEBUG on) or when ALLOW_SIMULATED_PAYMENTS is set on purpose.
    That way a production server can never show customers a pretend checkout by accident."""
    name = getattr(settings, 'PAYMENT_GATEWAY', 'simulated')
    if name == 'simulated' and (settings.DEBUG or getattr(settings, 'ALLOW_SIMULATED_PAYMENTS', False)):
        return SimulatedGateway()
    return None
