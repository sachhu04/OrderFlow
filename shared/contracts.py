from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Item(Input):
    product_id: Annotated[str, Field(min_length=1, max_length=80)]
    quantity: Annotated[int, Field(strict=True, ge=1, le=100)]


class Basket(Input):
    items: Annotated[list[Item], Field(min_length=1, max_length=40)]

    @field_validator("items")
    @classmethod
    def canonicalize(cls, items):
        if len({i.product_id for i in items}) != len(items):
            raise ValueError("Each product must appear once")
        return sorted(items, key=lambda i: i.product_id)


Scenario = Literal[
    "success", "decline", "delayed", "timeout", "lost_response", "duplicate_callback", "refund_failure"
]


class Checkout(Basket):
    scenario: Scenario = "success"


class Charge(Input):
    amount: Annotated[int, Field(gt=0, le=4000000000000)]
    scenario: Scenario = "success"
