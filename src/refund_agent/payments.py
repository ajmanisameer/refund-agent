"""The payment worker: sends a payout that has already been decided.

It can stop at any point and be started again, because the provider pays a payout id only once.
"""

from .shop import Store


class Stopped(Exception):
    """A visitor asked to see the worker break, so it did."""


def send(shop: Store, customer: str, payout_id: str, cents: int) -> None:
    shop.note(customer, payout_id, "The worker picked it up.")
    if shop.provider_pay(payout_id, cents):
        shop.note(customer, payout_id, "The provider paid it.")
    else:
        shop.note(customer, payout_id, "The provider had paid it already, so it sent nothing.")
    if shop.take_break():
        shop.note(customer, payout_id, "The worker stopped before writing that down.")
        raise Stopped
    shop.mark_sent(customer, payout_id)
    shop.note(customer, payout_id, "Written down as sent.")
