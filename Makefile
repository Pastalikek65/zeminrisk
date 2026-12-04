.PHONY: all test rust-test py-test frontend-test lint typecheck maturin-dev build up down sim serve validate-antakya docker-build clean fmt frontend-install frontend-dev frontend-build

all: lint typecheck test build

fmt:
	cargo fmt --all
	uv run ruff format .
	uv run ruff check --fix .

lint:
	cargo fmt --all -- --check
	cargo clippy --workspace --all-targets -- -D warnings
	uv run ruff check .

typecheck:
	uv run mypy packages/zemin-py/zemin

maturin-dev:
	uv run maturin develop --release --manifest-path crates/zemin-core/Cargo.toml

rust-test:
	cargo test --workspace --release

py-test:
	uv run pytest -q

frontend-test:
	cd frontend && npm test

test: rust-test py-test frontend-test

build:
	cargo build --workspace --release
	cd frontend && npm run build

frontend-install:
	cd frontend && npm ci

frontend-dev:
	cd frontend && npm run dev

frontend-build:
	cd frontend && npm run build

up:
	docker compose up -d

down:
	docker compose down

docker-build:
	docker build -t zeminrisk-api:latest .

sim:
	cargo run --release -p zemin-rt

serve:
	uv run python -m zemin.cli serve --port 8001 --reload

validate-antakya:
	uv run python -m zemin.cli validate-insar --event pazarcik_2023 --min-auc 0.60

clean:
	cargo clean
	rm -rf .venv data_sample.geojson
