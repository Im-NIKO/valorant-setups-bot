# Valorant Setups Bot

[![CI/CD](https://github.com/noxame/valorant-setups-bot/actions/workflows/ci.yml/badge.svg)](https://github.com/noxame/valorant-setups-bot/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12-blue)
![mypy](https://img.shields.io/badge/mypy-strict-informational)
![Docker](https://img.shields.io/badge/image-amd64%20%7C%20arm64-2496ED)

A Telegram bot that turns a private forum group into a structured, searchable library of
Valorant agent setups and lineups. Members submit screenshots and videos through a guided
wizard; the owner reviews them; the bot publishes each setup into the right map topic with a
stable ID, consistent hashtags and an auto-maintained pinned index.

> Bot UI is in Ukrainian (the audience); code, docs and commits are in English.

## Features

| | |
|---|---|
| **One-command bootstrap** | `/setup` creates a topic per map plus *Info* and *New* topics, pins a tag legend, locks map topics so only the bot posts there. Idempotent. |
| **Guided submission** | `/new` → agent → map → album (photos + videos, ≤10) → description → tags on one screen → preview. Albums are de-duplicated from Telegram's per-photo updates. |
| **Enforced structure** | Site and side are mandatory; utility tags are agent-specific; tags are always rendered in canonical order. Vocabulary lives in [`config/catalog.yaml`](config/catalog.yaml). |
| **Stable IDs** | `KJ-ASC-B-03` = agent · map · site · number. Counters are monotonic — numbers are never reused, so links and references never point at the wrong setup. |
| **Moderation** | Friends' submissions go to an owner queue with *Approve / Reject (with reason)*; authors are notified either way and credited in the post. |
| **Living index** | One pinned index per agent in each map topic, grouped by site, outdated setups struck through. Edited in place, auto-paginated over Telegram's 4096-char limit, self-healing if a page is deleted. |
| **Lifecycle** | `/edit`, `/outdated`, `/restore`, `/delete`, `/broken` (members report a setup broken after a patch). |
| **Search** | `/find kj asc b retake turret` — fuzzy over agents, maps, sites, sides and tags. |
| **Ops** | Nightly SQLite snapshot + JSON export sent to the owner, heartbeat-based Docker healthcheck, JSON logs, graceful shutdown. |

## Architecture at a glance

```mermaid
flowchart LR
    U[Telegram users] -- updates --> TG[(Telegram Bot API)]
    TG -- long polling --> D[aiogram Dispatcher]
    subgraph Bot container
      D --> MW[Album + access middleware]
      MW --> H[Handlers: wizard · moderation · manage · common]
      H --> P[Publisher service]
      H --> R[(Repository · SQLite)]
      P --> R
      P --> DOM[Domain: validation · IDs · rendering · search]
      BG[Background: heartbeat · nightly backup] --> R
    end
    P -- send/edit/pin --> TG
```

Layers depend inwards only: **domain** (pure Python, no Telegram, 100% unit-tested) ←
**db** ← **services** ← **bot handlers**. Details and design decisions:
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Tech stack

- **Runtime:** Python 3.12, aiogram 3 (asyncio), aiosqlite, pydantic-settings
- **Quality:** ruff, mypy `--strict`, pytest (unit + end-to-end through the real dispatcher with a fake Telegram session), pre-commit
- **Delivery:** multi-stage Docker image (uv, non-root, read-only FS), Docker Compose, GitHub Actions → GHCR (multi-arch) → Trivy scan → deploy to a self-hosted home-lab runner with health-gated automatic rollback

## Quick start (local)

```bash
cp .env.example .env          # fill BOT_TOKEN, OWNER_ID, GROUP_ID
make install                  # uv sync + pre-commit hooks
make check                    # lint + types + tests
make run
```

Telegram side (once):

1. Create the bot in **@BotFather**, put the token into `.env`.
2. Create a supergroup, enable **Topics**, add the bot as **admin** with *Manage topics*, *Pin messages*, *Delete messages*.
3. Send `/id` in the group to get `GROUP_ID`, and `/id` to the bot in private to get your `OWNER_ID`.
4. Send `/setup` in the group.

## Deployment

```bash
make up      # docker compose up -d --wait  (waits for the healthcheck)
make logs
```

CI/CD, the self-hosted runner, backups and restore are described in
[docs/OPERATIONS.md](docs/OPERATIONS.md).

## Commands

| Who | Command | What it does |
|---|---|---|
| members | `/new` | Submit a setup (published after review) |
| members | `/find <query>` | Search, e.g. `/find kj asc b retake` |
| members | `/broken <ID>` | Report a setup that stopped working |
| owner | `/setup` *(in group)* | Create/repair topic structure |
| owner | `/queue` | Review pending submissions |
| owner | `/edit` · `/outdated` · `/restore` · `/delete` `<ID>` | Manage a setup |
| owner | `/reindex` · `/backup` | Rebuild all indexes · send a backup now |

## Project layout

```
src/setups_bot/
├── domain/        # entities, validation, IDs, rendering, search — no I/O
├── db/            # repository + SQL migrations
├── services/      # Publisher (all writes to Telegram), background jobs
├── bot/           # handlers, keyboards, FSM states, middlewares, access control
├── catalog.py     # agents / maps / tags loaded from YAML
└── config.py      # env-based settings
tests/             # unit, repository, publisher and end-to-end flow tests
deploy/deploy.sh   # health-gated deploy with rollback
```

## Roadmap

- Inline mode (`@bot asc b`) to share setups in any chat
- Prometheus metrics endpoint (setups published, queue size, API latency) + Grafana dashboard
- Persistent FSM storage so a restart mid-wizard does not lose the draft
- Move to a VPS as `prod`, keep the home lab as `staging`

## License

MIT
