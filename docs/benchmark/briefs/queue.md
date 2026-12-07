# Brief: a job queue

A queue our workers pull jobs from over HTTP.

- `POST /jobs` with `{"payload": "…"}` (up to 1 kB of text) enqueues a job
  and answers 201 with `{"id": "…"}`.
- `POST /jobs/claim` with `{"worker": "w1"}` hands the caller one job that
  nobody holds: 200 with `{"id": "…", "payload": "…"}`, or 204 with no body
  if there is none. The worker then holds the job for 10 seconds (the
  lease). Order does not matter.
- `POST /jobs/{id}/ack` with `{"worker": "w1"}` marks the job done: 200. If
  that worker no longer holds the job (its lease ran out, or it was never
  theirs) the answer is 409 and nothing changes; 404 for an unknown job.

What matters:

- A job acknowledged with 201 is never lost: until some worker acks it, it
  can always be claimed again once nobody holds it, including after a crash.
- A job is never held by two workers at once: after a claim, no other claim
  returns that job for 10 seconds, crash or not. After the lease runs out
  without an ack, the job becomes claimable again.
- A job that was acked (200) is never handed out again.
- Performance: the 99th-percentile latency must stay at or below 10 ms at
  2,000 requests a second, half of them enqueues and half claims, with about
  10,000 jobs waiting in the queue; and acks must hold the same 10 ms at
  2,000 a second.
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
