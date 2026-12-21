.PHONY: help install lint typecheck test secrets dev

PYTHON := .venv/Scripts/python.exe
PYTEST := .venv/Scripts/pytest.exe
RUFF := .venv/Scripts/ruff.exe
MYPY := .venv/Scripts/mypy.exe

help:
	@echo "Targets: install, lint, typecheck, test, secrets, dev"

install:
	python -m venv .venv
	$(PYTHON) -m pip install --upgrade pip
	$(PYTHON) -m pip install -e ".[dev]"

lint:
	$(RUFF) check app tests

typecheck:
	$(MYPY) app

test:
	$(PYTEST)

secrets:
	.venv/Scripts/detect-secrets.exe scan --all-files --exclude-files "data/pack/.*"

dev:
	$(PYTHON) -m uvicorn app.main:app --reload --port 8000
