UV ?= uv
NPM ?= npm
LOCAL_ENV = $(if $(wildcard .env),--env-file ../../.env)

.PHONY: install serve dev-api dev-web test lint typecheck build e2e

install:
	cd apps/api && $(UV) sync --locked
	$(NPM) --prefix apps/web ci --ignore-scripts --no-audit --no-fund

serve:
	cd apps/api && $(UV) run --locked $(LOCAL_ENV) python -m uvicorn app.main:app --no-access-log --host 127.0.0.1 --port 3000

dev-api:
	cd apps/api && $(UV) run --locked $(LOCAL_ENV) python -m uvicorn app.main:app --no-access-log --reload --host 127.0.0.1 --port 8000

dev-web:
	$(NPM) --prefix apps/web run dev

test:
	cd apps/api && $(UV) run --locked python -m pytest -q

lint:
	cd apps/api && $(UV) run --locked ruff check app tests && $(UV) run --locked ruff format --check app tests
	$(NPM) --prefix apps/web run lint

typecheck:
	cd apps/api && $(UV) run --locked mypy app
	$(NPM) --prefix apps/web run typecheck

build:
	$(NPM) --prefix apps/web run build

e2e:
	$(NPM) --prefix apps/web run test:e2e
