// Command server is a product price catalog: Postgres is the store of record
// and Redis a read-through cache kept consistent by leases.
//
// A reader that finds a cache slot empty leaves its own lease there, reads
// Postgres, and fills the slot only if that lease is still in place. A writer
// commits to Postgres and then deletes the slot, lease included, so a reader
// whose read predates the commit can no longer fill. A crash between a
// writer's commit and its delete is covered by flushing the cache on start.
package main

import (
	"context"
	"encoding/json"
	"errors"
	"log"
	"net/http"
	"os"
	"runtime"
	"strconv"
	"sync/atomic"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"
	"github.com/redis/go-redis/v9"
)

// leasePrefix marks a cache value as a lease; any other value is a price.
const leasePrefix = "L"

var (
	// fill replaces the caller's lease with the price, and does nothing if
	// the slot holds anything else.
	fill = redis.NewScript(`
if redis.call('GET', KEYS[1]) == ARGV[1] then
	return redis.call('SET', KEYS[1], ARGV[2])
end
return false`)

	// release removes the caller's lease if it is still in the slot.
	release = redis.NewScript(`
if redis.call('GET', KEYS[1]) == ARGV[1] then
	return redis.call('DEL', KEYS[1])
end
return 0`)
)

type product struct {
	Price *int64 `json:"price"`
}

type server struct {
	db     *pgxpool.Pool
	cache  *redis.Client
	leases atomic.Uint64
}

func main() {
	ctx := context.Background()

	// Postgres and Redis share this machine with us, so the pools are sized
	// from its cores: enough connections to keep every core busy and let
	// commits group, not so many that the stores thrash.
	conns := 4 * runtime.NumCPU()

	cfg, err := pgxpool.ParseConfig(os.Getenv("DATABASE_URL"))
	if err != nil {
		log.Fatalf("parse DATABASE_URL: %v", err)
	}
	cfg.MaxConns = int32(conns)
	db, err := pgxpool.NewWithConfig(ctx, cfg)
	if err != nil {
		log.Fatalf("connect to postgres: %v", err)
	}
	if _, err := db.Exec(ctx, `CREATE TABLE IF NOT EXISTS products (id text PRIMARY KEY, price bigint NOT NULL)`); err != nil {
		log.Fatalf("create table: %v", err)
	}

	opts, err := redis.ParseURL(os.Getenv("REDIS_URL"))
	if err != nil {
		log.Fatalf("parse REDIS_URL: %v", err)
	}
	opts.PoolSize = conns
	cache := redis.NewClient(opts)
	// A previous instance may have died between committing a price and
	// deleting its cache slot. Nothing may be served from that cache.
	if err := cache.FlushDB(ctx).Err(); err != nil {
		log.Fatalf("flush cache: %v", err)
	}

	s := &server{db: db, cache: cache}
	mux := http.NewServeMux()
	mux.HandleFunc("GET /health", func(http.ResponseWriter, *http.Request) {})
	mux.HandleFunc("GET /products/{id}", s.get)
	mux.HandleFunc("PUT /products/{id}", s.put)
	log.Fatal(http.ListenAndServe(":"+os.Getenv("PORT"), mux))
}

func (s *server) get(w http.ResponseWriter, r *http.Request) {
	// Detached from the client: a request that took a lease finishes with it.
	ctx := context.WithoutCancel(r.Context())
	id := r.PathValue("id")
	key := "product:" + id
	lease := leasePrefix + strconv.FormatUint(s.leases.Add(1), 10)

	// One atomic step: read the slot and, if it is empty, leave our lease.
	cached, err := s.cache.SetArgs(ctx, key, lease, redis.SetArgs{Mode: "NX", Get: true}).Result()
	held := errors.Is(err, redis.Nil)
	switch {
	case held:
	case err != nil:
		log.Printf("cache read %q: %v", id, err) // Postgres can still answer.
	case cached[:1] != leasePrefix:
		if price, err := strconv.ParseInt(cached, 10, 64); err == nil {
			writePrice(w, price)
			return
		}
	}

	var price int64
	if err := s.db.QueryRow(ctx, `SELECT price FROM products WHERE id = $1`, id).Scan(&price); err != nil {
		if held {
			if err := release.Run(ctx, s.cache, []string{key}, lease).Err(); err != nil {
				log.Printf("release lease %q: %v", id, err)
			}
		}
		if errors.Is(err, pgx.ErrNoRows) {
			http.NotFound(w, r)
			return
		}
		log.Printf("read %q: %v", id, err)
		http.Error(w, "database unavailable", http.StatusServiceUnavailable)
		return
	}

	if held {
		err := fill.Run(ctx, s.cache, []string{key}, lease, strconv.FormatInt(price, 10)).Err()
		if err != nil && !errors.Is(err, redis.Nil) {
			log.Printf("cache fill %q: %v", id, err)
		}
	}
	writePrice(w, price)
}

func (s *server) put(w http.ResponseWriter, r *http.Request) {
	var body product
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil || body.Price == nil {
		http.Error(w, `body must be {"price": n}`, http.StatusBadRequest)
		return
	}
	// Detached from the client: once the commit is attempted, the delete
	// must follow whether or not anyone is still waiting for the answer.
	ctx := context.WithoutCancel(r.Context())
	id := r.PathValue("id")

	_, commitErr := s.db.Exec(ctx,
		`INSERT INTO products (id, price) VALUES ($1, $2) ON CONFLICT (id) DO UPDATE SET price = EXCLUDED.price`,
		id, *body.Price)

	// A failed commit may still have reached the database, so the slot is
	// deleted either way. If it cannot be deleted the cache may hold a price
	// the database no longer does, and the only safe way on is the one a
	// crash takes: stop, and flush on the next start.
	if err := s.invalidate(ctx, "product:"+id); err != nil {
		log.Fatalf("delete cache slot %q after commit: %v", id, err)
	}
	if commitErr != nil {
		log.Printf("write %q: %v", id, commitErr)
		http.Error(w, "database unavailable", http.StatusServiceUnavailable)
		return
	}
	writePrice(w, *body.Price)
}

// invalidate deletes a cache slot, riding out a brief Redis outage.
func (s *server) invalidate(ctx context.Context, key string) error {
	var err error
	for wait := 10 * time.Millisecond; wait < time.Second; wait *= 2 {
		if err = s.cache.Del(ctx, key).Err(); err == nil {
			return nil
		}
		time.Sleep(wait)
	}
	return err
}

func writePrice(w http.ResponseWriter, price int64) {
	w.Header().Set("Content-Type", "application/json")
	json.NewEncoder(w).Encode(product{Price: &price})
}
