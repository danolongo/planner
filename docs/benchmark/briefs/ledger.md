# Brief: a money-transfer ledger

An internal ledger that moves money between accounts. Amounts are whole
numbers of cents.

- `PUT /accounts/{id}` with `{"balance": n}` opens an account with that
  balance and answers 201; if the account exists it answers 409 and changes
  nothing.
- `GET /accounts/{id}` answers 200 with `{"balance": n}`, or 404.
- `PUT /transfers/{id}` with `{"from": "a", "to": "b", "amount": n}` moves
  `n` cents. The id is chosen by the client. It answers 200 with
  `{"status": "completed"}` if the money moved, 409 with
  `{"status": "rejected"}` if `from` does not hold enough, and 404 if either
  account does not exist. Clients retry on timeouts and errors with the same
  id: a retry must get the same answer as the first attempt, and the money
  must move at most once.

What matters:

- No balance is ever negative.
- Money is neither created nor destroyed: the sum of all balances never
  changes.
- A transfer answered `completed` has moved, exactly once, and stays moved
  across a crash. A transfer answered `rejected` never moves later.
- Performance: the 99th-percentile latency of transfers must stay at or
  below 20 ms at 1,000 transfers a second. There are 1,000 accounts; 20% of
  transfers involve one of 10 busy accounts, in either direction; 10% of
  requests are retries of an earlier transfer.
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
