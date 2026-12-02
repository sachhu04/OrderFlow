PYTHON ?= python3
VENV = .venv/bin
.PHONY: configure up down observe seed migrate logs lab observe-lab reset-faults deps lint test integration browser load fault-timeout fault-pool fault-worker audit
configure:
	$(PYTHON) scripts/configure.py
up down observe seed migrate logs lab observe-lab reset-faults:
	$(PYTHON) scripts/stack.py $@
deps:
	python3.12 -m venv .venv
	$(VENV)/pip install -r requirements-dev.txt
	cd frontend && npm ci
lint:
	$(VENV)/ruff check services shared scripts migrations tests
	cd frontend && npm run build
test:
	$(VENV)/pytest -q tests/unit
integration: lab
	ORDERFLOW_LIVE=1 $(VENV)/pytest -q tests/integration tests/e2e/test_checkout.py
browser: lab
	$(PYTHON) -m scripts.browser_matrix
load: lab
	$(VENV)/python -m scripts.load
fault-timeout fault-pool fault-worker: lab
	$(VENV)/python -m scripts.faults $(patsubst fault-%,%,$@)
audit:
	cd frontend && npm audit
	uvx pip-audit -r requirements.txt
