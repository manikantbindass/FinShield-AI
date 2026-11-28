.PHONY: demo up down test lint web build train generate
PYTHON ?= python

demo:
	$(PYTHON) -m scripts.configure_demo

up:
	docker compose up --build -d --wait

down:
	docker compose down

test:
	$(PYTHON) -m pytest --cov=apps.api --cov=services --cov-report=term-missing

lint:
	$(PYTHON) -m ruff check .
	$(PYTHON) -m ruff format --check .
	npm --prefix apps/web run lint
	npm --prefix apps/web run typecheck

web:
	npm --prefix apps/web run dev

build:
	npm --prefix apps/web run build

train:
	$(PYTHON) -m ml.pipelines.train

generate:
	$(PYTHON) -m scripts.generate_data
