# Operations runbook

## Environments

| | Where | How it is updated |
|---|---|---|
| **dev** | your machine, `make run` with a separate test bot and test group | manually |
| **homelab** (current prod) | home-lab host, Docker Compose in `/opt/setups-bot` | CI on every push to `main` |
| **vps** (planned) | rented VPS | same pipeline, second deploy job |

Use a **separate bot token and group for dev**: two processes polling with the same token
steal each other's updates.

## Pipeline

```
push to main
  └─ quality: ruff · mypy --strict · pytest (coverage ≥ 75%)
       └─ image: buildx amd64+arm64 → ghcr.io/noxame/valorant-setups-bot:{sha-xxxxxxx, latest}
            └─ Trivy scan → GitHub Security tab
                 └─ deploy (self-hosted runner, label `homelab`):
                      sync compose.yaml + catalog.yaml → deploy.sh sha-xxxxxxx
                        ├─ pull + up --wait (healthcheck must pass within 120 s)
                        └─ on failure: print logs, roll back to the previous tag, fail the job
```

Pull requests run only the `quality` job.

## One-time home-lab setup

```bash
sudo mkdir -p /opt/setups-bot && sudo chown "$USER" /opt/setups-bot
cd /opt/setups-bot
# create .env from .env.example with the real token and ids
chmod 600 .env

# If the GHCR package is private, let Docker pull it (token with read:packages):
echo "$GHCR_TOKEN" | docker login ghcr.io -u noxame --password-stdin
```

Register the GitHub Actions runner on the host with the extra label `homelab` (the runner
user must be in the `docker` group). In the repository settings:

- **Variables:** `DEPLOY_ENABLED=true`, optionally `DEPLOY_DIR=/opt/setups-bot`
- **Environments:** create `homelab` (add required reviewers if you want manual approval)

To use your private registry instead of GHCR, change `IMAGE` in `ci.yml` and `.env`.

## Day-2 tasks

| Task | How |
|---|---|
| Add an agent / map / tag | Edit `config/catalog.yaml`, push. Then `/setup` in the group creates topics for new maps. Never rename existing `code`s. |
| A setup broke after a patch | `/outdated KJ-ASC-B-03` (or members use `/broken`) |
| Index looks wrong | `/reindex` |
| Manual backup | `/backup` in the bot, or `make backup` on the host |
| Logs | `docker compose logs -f bot` (JSON lines; pipe to `jq`) |
| Roll back by hand | `cd /opt/setups-bot && bash deploy.sh sha-<older>` (copy `deploy/deploy.sh` there or run from a checkout with `DEPLOY_DIR`) |

## Restore from backup

```bash
cd /opt/setups-bot
docker compose stop bot
docker compose cp ./setups_YYYY-MM-DD_HHMM.db bot:/app/data/setups.db
docker compose start bot
```

Messages already in the group are untouched; run `/reindex` to make indexes match the
restored database.

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| Container `unhealthy`, logs stop | Event loop blocked or network down; heartbeat goes stale. Check host connectivity. |
| `Conflict: terminated by other getUpdates request` | The same token is running elsewhere (dev and prod sharing a token). |
| `not enough rights to manage topics` / pin fails | Bot is not admin or lacks *Manage topics* / *Pin messages*. |
| `/setup` says GROUP_ID mismatch | `.env` has the wrong id; use `/id` in the group. |
| Friend gets no reaction from the bot | They are not a member of the group (membership is cached for 10 min). |
