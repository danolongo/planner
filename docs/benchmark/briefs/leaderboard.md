# Brief: a game leaderboard

A leaderboard for one game.

- `PUT /players/{id}/score` with `{"score": n}` (a non-negative integer)
  reports a score. The server keeps each player's best score and answers 200
  with `{"best": m}`, the player's best after this report.
- `GET /players/{id}` answers 200 with `{"best": m, "rank": r}`, or 404 for
  a player who never reported. Rank is 1 plus the number of players with a
  strictly higher best.
- `GET /leaderboard` answers 200 with `{"top": [{"id": "…", "best": m}, …]}`:
  the 10 players with the highest best, highest first, ties in ascending
  order of id.

What matters:

- A player's best never goes down, and it is the highest score of theirs the
  server ever acknowledged, including across a crash.
- `rank` and the leaderboard may be up to 1 second behind the scores, never
  more: one second after writes stop they are exactly right, also after a
  crash and restart.
- Performance: the 99th-percentile latency of all requests must stay at or
  below 10 ms at 2,000 requests a second: 70% leaderboard reads, 20% player
  reads and 10% score reports, with 20,000 players.
## Fixed by the user (the same for every design)

- **Stack:** Go (installed, 1.2x), PostgreSQL 16, and optionally Redis 7.
- **Contract with the test rig:** the backend is one directory. It is built
  with `go build -o server .` and started as `./server`. It must listen on
  `$PORT`, and answer `GET /health` with 200 once it is ready to serve.
  All request and response bodies are JSON.
- **Postgres** is at `$DATABASE_URL`: an empty database. Create your schema
  at start-up (idempotently: the server is restarted against the same
  database). Postgres is the store of record.
- **Redis** is at `$REDIS_URL`. It keeps running when your server crashes,
  but it is not set up for durability and could be emptied by an operator.
  Unless the brief says otherwise, losing Redis may cost performance but
  must not cost correctness.
- **Deployment:** a single server process on this machine: a 4-core virtual
  machine that also runs Postgres, Redis and the load generator. This
  machine is the deployment target.
- **Failures to survive:** the server process can be killed (SIGKILL) at any
  moment and restarted a moment later. Clients retry. Postgres and Redis
  themselves are not restarted.
- The user will test the result with their own hidden tests: functional
  checks, races with the server killed mid-run, and the performance target
  at the stated load.
