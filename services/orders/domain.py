TRANSITIONS = {
    "PENDING": {"INVENTORY_RESERVED", "FAILED", "COMPENSATION_PENDING"},
    "INVENTORY_RESERVED": {"PAYMENT_PENDING", "COMPENSATION_PENDING"},
    "PAYMENT_PENDING": {"PAYMENT_UNCERTAIN", "FINALIZING", "COMPENSATION_PENDING"},
    "PAYMENT_UNCERTAIN": {"PAYMENT_PENDING", "FINALIZING", "COMPENSATION_PENDING"},
    "FINALIZING": {"CONFIRMED", "REFUND_PENDING"},
    "COMPENSATION_PENDING": {"FAILED", "CANCELLED"},
    "REFUND_PENDING": {"REFUNDED"},
}
TERMINAL = {"CONFIRMED", "FAILED", "CANCELLED", "REFUNDED"}


def validate_transition(current, target):
    if target not in TRANSITIONS.get(current, set()):
        raise ValueError(f"Invalid transition {current} to {target}")


def total(items):
    return sum(item["price"] * item["quantity"] for item in items)
