# Brief: a rate-limiting service

Our API gateway will ask this service whether to let a request through. We
bill on these limits, so they have to be exact.

- `PUT /limits/{key}` with `{"limit": N, "window_seconds": W}` sets the limit
  for a key (an API customer) and answers 200. Setting it again replaces it.
- `POST /limits/{key}/hit` records one request for the key. It answers 200
  with `{"allowed": true, "remaining": n}` if the request may pass, 429 with
  `{"allowed": false, "retry_after_ms": n}` if not, and 404 if the key has
  no limit.

What matters:

- Hard guarantee: for every key, in every period of `W` seconds, wherever
  that period starts, at most `N` hits are allowed. A fixed window that
  resets on the minute is not acceptable, because it lets `2N` through
  across the boundary.
- It must not be needlessly strict either: a customer who keeps sending
  above their limit must get at least 90% of `N` allowed in each `W` seconds.
- The guarantee holds across a crash and restart of the server. It is
  acceptable for it to rest on Redis staying up.
- Performance: the 99th-percentile latency of `hit` must stay at or below
  3 ms at 4,000 hits a second spread evenly over 500 keys, each with a
  limit of 20 per 5 seconds (so about half of the hits are refused).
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
