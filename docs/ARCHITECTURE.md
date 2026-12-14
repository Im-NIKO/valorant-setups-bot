# Architecture

## Goals

1. **Structure is enforced, not hoped for.** Nobody has to remember tag spelling or which
   topic a post goes to.
2. **The group is a view, the database is the truth.** Captions, indexes and announcements
   are rendered from SQLite and can be regenerated at any time (`/reindex`).
3. **Cheap to run, easy to recover.** One container, one SQLite file, nightly backups
   delivered off-host.

## Layers

```
bot/handlers  ──►  services/publisher  ──►  domain (pure)
      │                    │
      └──────────►  db/repository  ◄──────┘
```

| Layer | Responsibility | Depends on |
|---|---|---|
| `domain` | Entities, validation rules, ID format, caption/index rendering, search | stdlib + catalog |
| `db` | Persistence, migrations, backups | domain |
| `services` | Side effects in Telegram (albums, pins, topics), background jobs | domain, db, aiogram |
| `bot` | Conversation flow, keyboards, access control | everything above |

The domain layer has no Telegram or database imports, so rendering and rules are tested
as plain functions. The composition root (`bot/app.py`) is the only place that knows how
the pieces are wired; handlers receive dependencies through aiogram's DI by parameter name.

## Main flows

### Submission and moderation

```mermaid
sequenceDiagram
    participant F as Friend
    participant B as Bot
    participant O as Owner
    participant G as Group
    F->>B: /new → agent → map → album → description → tags
    B->>B: validate (site, side, utility belongs to agent, ≤1024-char caption)
    B-->>F: preview
    F->>B: Submit for review
    B->>B: INSERT status=pending
    B-->>O: preview + [Approve] [Reject]
    O->>B: Approve
    B->>B: reserve number in series KJ-ASC-B
    B->>G: album → map topic
    B->>G: edit pinned index (or create + pin)
    B->>G: announcement → "New" topic
    B-->>F: "published" + link
```

The owner skips the queue: their preview has a *Publish* button instead.

## Key decisions

**Forum group, not a channel.** Telegram channels have no topics, and a channel's linked
discussion group cannot have topics either. A supergroup with topics, where map topics are
closed to non-admins, behaves like a set of read-only channels with one shared member list.

**Monotonic per-series counters** (`counters` table, `INSERT … ON CONFLICT … RETURNING`).
`MAX(n)+1` would reuse a number after a deletion, and an old link or a friend's message
saying "use KJ-ASC-B-03" would silently point at a different setup.

**Site is immutable after publishing.** It is part of the ID. Changing it would require a
new ID, which is semantically a new setup — so the edit flow hides the site row.

**Media cannot be edited.** Telegram does not allow adding/removing items of a sent album.
Rather than a fragile delete-and-repost (which would break every existing link), media
changes are done as delete + new setup.

**Album buffering middleware.** Telegram delivers an album as N updates with a shared
`media_group_id`. The first update waits ~0.6 s, collects the rest, and the handler runs
once with the whole album.

**Index pages are edited, not re-posted.** Re-posting would spam the topic and lose the
pin. Pages are paginated below the 4096-char limit, extra pages are deleted, and if someone
deletes a page manually the bot recreates and re-pins it.

**SQLite over Postgres.** Single writer, tiny dataset, zero ops. WAL mode, an
`asyncio.Lock` around writes, and the online backup API for consistent snapshots. The
repository interface would allow swapping the engine if that ever changed.

**In-memory FSM storage.** Wizard state is short-lived; losing it on restart costs the
user one `/new`. Persisting it would add a dependency for little benefit at this scale.
Listed in the roadmap.

**Catalog in YAML, codes are stable keys.** Adding an agent or a tag is a config change,
deployed by CI (the deploy job syncs `config/catalog.yaml`). Codes are referenced by IDs
and callback data, so they are validated at startup and must never be renamed.

**Heartbeat-based healthcheck.** A long-polling bot has no HTTP port to probe. A
background task touches a file every 30 s; the Docker `HEALTHCHECK` fails if it is older
than 90 s. This catches a blocked event loop, not just a dead process, and it is what
`docker compose up --wait` and the rollback in `deploy.sh` rely on.

## Testing strategy

| Level | What | Where |
|---|---|---|
| Unit | Validation, IDs, rendering, pagination, search, keyboards (incl. 64-byte callback limit), album middleware, access cache | `test_domain.py`, `test_bot_units.py` |
| Integration | Repository against a real SQLite file: migrations, counters under concurrency, backup | `test_repository.py` |
| Service | Publisher against a fake Bot: album vs single media, index create/edit/recreate, topics bootstrap idempotency | `test_publisher.py` |
| End-to-end | Real `Dispatcher` fed with raw Telegram updates and a fake HTTP session: full wizard, moderation approve/reject, access denial, search | `test_flows.py` |

## Known limitations

- Members are verified by group membership with a 10-minute cache: someone removed from
  the group keeps access for up to 10 minutes.
- Index links (`t.me/c/...`) work only for group members — intended for a private group.
- Document-type uploads (uncompressed screenshots) are not accepted; Telegram cannot mix
  documents with photos/videos in one album.
