# Brief: a link shortener

I need a link shortener.

- `POST /links` with `{"url": "https://…"}` creates a link and answers 201
  with `{"code": "…"}`: a code of at most 10 URL-safe characters that I can
  put in a URL. The body may also carry `"alias": "my-name"` (3–32
  characters, letters, digits, `-`); then the code is the alias, and if that
  alias is already taken the answer is 409.
- `GET /r/{code}` answers 302 with a `Location` header holding the URL, or
  404 for an unknown code. This is the hot path.
- `GET /links/{code}` answers 200 with `{"url": "…", "hits": n}`, where
  `hits` is how many times the link was redirected, or 404.

What matters:

- Two links never share a code, and a link that was acknowledged with 201 is
  never lost, even if the server is killed right after.
- Hit counts may lag by up to 2 seconds. Without a crash they are exact once
  that lag has passed. A crash may lose the hits of the 2 seconds before it,
  and nothing older. A hit is never counted twice.
- Performance: the 99th-percentile latency of all requests must stay at or
  below 5 ms at 3,000 requests a second, where 95% are redirects and 5%
  create links. There are about 10,000 links, and 80% of redirects go to the
  100 most popular ones.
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
