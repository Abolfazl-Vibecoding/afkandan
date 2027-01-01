PYTHON ?= python3

.PHONY: run diagnose version test check lint typecheck verify install desktop clean

run:
	$(PYTHON) -m afkandan

diagnose:
	$(PYTHON) -m afkandan --diagnose

version:
	$(PYTHON) -m afkandan --version

check:
	$(PYTHON) -m compileall -q afkandan tests

lint:
	$(PYTHON) -m ruff check .
	$(PYTHON) -m ruff format --check .

typecheck:
	$(PYTHON) -m mypy

test:
	$(PYTHON) -m unittest discover -s tests -v

verify: check lint typecheck test

install:
	$(PYTHON) -m pip install -e .

desktop:
	install -Dm644 packaging/afkandan.desktop "$(HOME)/.local/share/applications/afkandan.desktop"
	install -Dm644 afkandan/assets/afkandan.svg "$(HOME)/.local/share/icons/hicolor/scalable/apps/afkandan.svg"
	@echo "Desktop entry and icon installed for the current user."

clean:
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	rm -rf build dist *.egg-info .pytest_cache .mypy_cache
