# Prefer a project virtualenv. Existing Conda installations keep their default.
PYTHON ?= $(if $(wildcard .venv/bin/python),"$(CURDIR)/.venv/bin/python",conda run --no-capture-output -n reme python)

.PHONY: app server setup models build test test-live check docs

app: build
	FLOWDIVE_PYTHON="$$($(PYTHON) -c 'import sys; print(sys.executable)')" macos/.build/FlowDive.app/Contents/MacOS/FlowDive

server:
	./server/serve.sh

setup:
	$(PYTHON) -m pip install -e "./agent[test]" -e "./server[test]"

models:
	$(PYTHON) -m flowdive.components.speech.download

build:
	$(PYTHON) -c "from flowdive import FlowDive; FlowDive()"
	./macos/build.sh

test:
	cd agent && $(PYTHON) -m pytest -q
	cd server && $(PYTHON) -m pytest -q
	$(PYTHON) -m pytest -q -o asyncio_default_fixture_loop_scope=function tests/e2e
	$(PYTHON) tests/e2e/native.py

test-live:
	$(PYTHON) tests/live/foreground.py --speech
	$(PYTHON) tests/live/background.py
	PATH="$$($(PYTHON) -c 'import os, sys; print(os.path.dirname(sys.executable))'):$$PATH" bash tests/live/voice.sh

check:
	cd agent && $(PYTHON) -m ruff check src tests
	cd agent && $(PYTHON) -m ruff format --check src tests

docs:
	cd github-pages && npm ci && npm run build
