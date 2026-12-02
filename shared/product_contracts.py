from typing import Annotated
from pydantic import Field, field_validator
from shared.contracts import Input


class Product(Input):
    sku: Annotated[str, Field(pattern=r"^[A-Z0-9-]{2,40}$")]
    name: Annotated[str, Field(min_length=2, max_length=100)]
    category: Annotated[str, Field(min_length=2, max_length=48)]
    description: Annotated[str, Field(max_length=1500)]
    price: Annotated[int, Field(strict=True, gt=0, le=100000000)]
    image: Annotated[str, Field(pattern=r"^(/products/[a-z0-9_-]+\.webp)?$")] = ""
    active: bool = True


class Adjustment(Input):
    delta: Annotated[int, Field(strict=True, ge=-100000, le=100000)]
    reason: Annotated[str, Field(min_length=2, max_length=240)]

    @field_validator("delta")
    @classmethod
    def nonzero(cls, value):
        if not value:
            raise ValueError("Adjustment must change stock")
        return value
