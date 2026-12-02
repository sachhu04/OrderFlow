import os
import pytest
from scripts import lab


def pytest_collection_modifyitems(items):
    if os.getenv("ORDERFLOW_LIVE") != "1":
        for item in items:
            if "live" in item.keywords:
                item.add_marker(pytest.mark.skip(reason="Set ORDERFLOW_LIVE=1 after make lab"))


@pytest.fixture(scope="session")
def operator():
    lab.require_lab()
    return lab.admin()


@pytest.fixture
def buyer():
    return lab.customer()


@pytest.fixture
def stocked(operator):
    return lab.product(operator)
