# infra

Local dev dependencies:

```sh
docker compose -f infra/docker-compose.yml up -d
```

| Service | Port | Credentials |
|---|---|---|
| Postgres 17 | 5433 (host; override with `POSTGRES_HOST_PORT`) | `interview` / `interview`, db `interview` |
| LiveKit server (`--dev`) | 7880 (ws), 7881/tcp, 7882/udp | `devkey` / `secret` |

LiveKit is pinned to the version verified in Phase 0 (v1.13.11).
