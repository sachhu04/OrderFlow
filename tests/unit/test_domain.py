import pytest
from pydantic import ValidationError
from services.orders.domain import total, validate_transition, TERMINAL
from shared.contracts import Checkout
from shared.product_contracts import Adjustment


def test_server_price_snapshot_total():
    assert total([{"price": 125, "quantity": 3}, {"price": 1999, "quantity": 2}]) == 4373


@pytest.mark.parametrize("state", sorted(TERMINAL))
def test_terminal_state_cannot_charge_again(state):
    with pytest.raises(ValueError):
        validate_transition(state, "PAYMENT_PENDING")


@pytest.mark.parametrize(
    "left,right",
    [("PENDING", "CONFIRMED"), ("PAYMENT_UNCERTAIN", "FAILED"), ("FINALIZING", "CANCELLED")],
)
def test_unsafe_transitions(left, right):
    with pytest.raises(ValueError):
        validate_transition(left, right)


def test_ambiguous_payment_can_reconcile():
    validate_transition("PAYMENT_PENDING", "PAYMENT_UNCERTAIN")
    validate_transition("PAYMENT_UNCERTAIN", "FINALIZING")
    validate_transition("FINALIZING", "REFUND_PENDING")


@pytest.mark.parametrize("n", [0, -1, 101, 1.2, True])
def test_invalid_cart_quantities(n):
    with pytest.raises(ValidationError):
        Checkout(items=[{"product_id": "a", "quantity": n}])


def test_duplicate_items_rejected_and_lock_order_canonical():
    with pytest.raises(ValidationError):
        Checkout(items=[{"product_id": "a", "quantity": 1}] * 2)
    data = Checkout(items=[{"product_id": id, "quantity": 1} for id in ("z", "a")])
    assert [i.product_id for i in data.items] == ["a", "z"]


def test_zero_adjustment_rejected():
    with pytest.raises(ValidationError):
        Adjustment(delta=0, reason="invalid")
