# Polyglot E-Commerce & Flash-Sale Engine

[![CI](https://github.com/mauroflesia/polyglot-ecommerce-engine/actions/workflows/ci.yml/badge.svg)](https://github.com/mauroflesia/polyglot-ecommerce-engine/actions/workflows/ci.yml)
![Python 3.13+](https://img.shields.io/badge/python-3.13%2B-blue)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

A portfolio-grade Python backend engine engineered for high-contention **Flash-Sale** workloads using **Polyglot Persistence**: **SQL (SQLAlchemy 2.0 + Alembic)** for ACID transactional integrity, **MongoDB (PyMongo)** for polymorphic product specifications and audit logging, and **Redis (redis-py)** for Cache-Aside read acceleration and anti-bot rate limiting.

---

## Why Polyglot Persistence?

Rather than forcing every access pattern into a single database, each engine owns the workload it excels at:

| Layer | Engine | Responsibility | Key Guarantees |
| --- | --- | --- | --- |
| **Transactional Core** | SQL (`SQLAlchemy 2.0` + `Alembic`) | `Customer`, `ProductInventory`, `Order`, `OrderItem` in 3NF | ACID atomic stock deduction, row-level locking (`.with_for_update()`), historical `unit_price` freeze, `CheckConstraint` invariants, zero N+1 via nested `selectinload` |
| **Catalog & Audit** | NoSQL (`MongoDB` / `mongomock`) | `product_specs` & `audit_events` collections | Polymorphic BSON specs keyed by `sku`, atomic dot-notation `$set` partial updates, queryable UTC audit trail (`$gte` ranges) |
| **Speed & Protection** | RAM (`Redis` / `fakeredis`) | `ProductCacheService` & `RateLimiter` | Cache-Aside product detail views with TTL + explicit invalidation, fixed-window anti-bot throttling (`INCR` + first-hit `EXPIRE`) |

---

## Architecture

### Flash-Sale Purchase & Read Flow

```mermaid
flowchart LR
    Client["Client / CLI"] --> Service["FlashSaleService"]
    Service -->|"1. Check & Consume"| RateLimiter["Redis RateLimiter (INCR + EXPIRE)"]
    RateLimiter -->|"Blocked"| Audit["MongoDB audit_events"]
    RateLimiter -->|"Allowed"| SqlRepo["SQL Repository (ACID + Row Lock)"]
    SqlRepo -->|"Rollback on Domain Error"| Audit
    SqlRepo -->|"Committed Order"| Cache["Redis ProductCache (Invalidate Key)"]
    Cache -->|"2. Record Confirmation"| Audit
    Service -.->|"Cache-Aside Read"| Cache
    Service -.->|"Enrich Specs"| Specs["MongoDB product_specs"]
```

### Key Architectural Highlights

- **Zero Overselling (ACID Rollback):** Multi-item orders validate and deduct inventory atomically; if any item lacks stock or violates domain rules, SQL rolls back all prior deductions and MongoDB records an `ORDER_REJECTED` audit event.
- **Historical Price Integrity:** `OrderItem.unit_price` freezes the product price at purchase time so subsequent catalog price updates never rewrite past order totals.
- **Zero N+1 Queries:** Customer order histories load `Order -> items -> product` with nested `selectinload`, verified by a SQLAlchemy engine query-counter test.
- **Strict Type Safety & Clean Architecture:** Packaged with `src-layout`, `py.typed`, `mypy --strict`, `ruff` (`E`, `F`, `I`), and `pydantic-settings` environment configuration.

---

## Project Structure

```text
polyglot-ecommerce-engine/
├── migrations/
│   ├── env.py
│   └── versions/
│       └── fecbf097ed0d_create_initial_3nf_relational_schema.py
├── src/polyglot_ecommerce/
│   ├── config.py                         # Pydantic Settings (.env driven)
│   ├── py.typed                          # PEP 561 typed package marker
│   ├── domain/
│   │   ├── enums.py                      # OrderStatus, AuditEventType
│   │   └── exceptions.py                 # Domain exception hierarchy
│   ├── persistence/
│   │   ├── sql/
│   │   │   ├── database.py               # Engine, SQLite PRAGMA FK, Session factory
│   │   │   ├── models.py                 # 3NF ORM models, indexes, CheckConstraints
│   │   │   └── repository.py             # ACID order writes & eager-loaded reads
│   │   ├── nosql/
│   │   │   └── mongo_repository.py       # Polymorphic specs ($set) & audit queries
│   │   └── cache/
│   │       ├── product_cache.py          # Cache-Aside with TTL & invalidation
│   │       └── rate_limiter.py           # Fixed-window INCR/EXPIRE rate limiter
│   ├── services/
│   │   └── flash_sale_service.py         # Polyglot Flash-Sale orchestrator
│   └── cli/
│       └── main.py                       # Self-contained end-to-end CLI demo
├── tests/
│   ├── conftest.py                       # In-memory SQLite, mongomock, fakeredis fixtures
│   ├── test_sql_repository.py            # Price freeze, ACID rollback, zero N+1
│   ├── test_nosql_and_cache.py           # Dot-notation $set, $gte audit, cache, rate limit
│   ├── test_flash_sale_service.py        # End-to-end polyglot orchestration flows
│   └── test_edge_cases.py                # Parametrized validation, concurrency, CLI test
├── .env.example
├── alembic.ini
└── pyproject.toml
```

---

## Tech Stack

- **Language & Runtime:** Python 3.13+
- **Persistence:** SQLAlchemy 2.0, Alembic, PyMongo, Redis (`redis-py`)
- **Configuration:** `pydantic-settings`
- **Testing & Quality Gate:** `pytest`, `mongomock`, `fakeredis`, `mypy --strict`, `ruff`

---

## Quickstart & CLI Demo

### 1. Clone and set up the virtual environment

```bash
git clone https://github.com/mauroflesia/polyglot-ecommerce-engine.git
cd polyglot-ecommerce-engine
python -m venv .venv
```

Activate `.venv`:

- **Windows (PowerShell):** `.venv\Scripts\Activate.ps1`
- **macOS / Linux:** `source .venv/bin/activate`

### 2. Install in editable mode with dev dependencies

```bash
pip install -e ".[dev]"
```

### 3. Configure environment variables (optional)

Copy `.env.example` to `.env` if you want to customize database URLs, cache TTL, or rate-limit thresholds (`pydantic-settings` provides local defaults automatically):

```env
DATABASE_URL=sqlite:///./ecommerce.db
MONGO_DB_NAME=polyglot_ecommerce
MONGO_URI=mongodb://localhost:27017
REDIS_URL=redis://localhost:6379/0
CACHE_TTL_SECONDS=300
MAX_REQUESTS=5
WINDOW_SECONDS=60
```

### 4. Run the Flash-Sale CLI Demo

The CLI runs fully self-contained in memory (SQLite `:memory:` + `mongomock` + `fakeredis`) and demonstrates cache warming, atomic purchase with cache invalidation, out-of-stock rejection, anti-bot rate limiting, and MongoDB audit counts:

```bash
python -m polyglot_ecommerce.cli.main --max-requests 2
```

---

## Database Migrations (Alembic)

Alembic dynamically loads `DATABASE_URL` from `Settings`. You can verify the full forward and rollback cycle locally:

```bash
alembic upgrade head
alembic downgrade base
alembic upgrade head
```

---

## Quality Gate & Test Suite

All 15 tests run fast and deterministically without external services using real in-memory engines (`sqlite:///:memory:`, `mongomock`, `fakeredis`):

```bash
pytest -v --cov=polyglot_ecommerce --cov-report=term-missing --cov-fail-under=90
mypy src tests migrations
ruff check .
ruff format --check .
```

---

## Roadmap

- **Phase V — HTTP API Layer:** Expose `FlashSaleService` via **FastAPI** with dependency injection, Pydantic request/response contracts, and OpenAPI documentation.
- **Phase VI — Containerization & CI:** Add `Dockerfile` + `docker-compose.yml` (PostgreSQL, MongoDB, Redis) and a GitHub Actions workflow enforcing `ruff`, `mypy --strict`, Alembic migration checks, and `pytest`.

---

## License

This project is licensed under the MIT License — see the [LICENSE](LICENSE) file for details.
