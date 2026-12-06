// Command server is an inventory backend. A reservation is one conditional
// UPDATE, so Postgres's row lock is the only arbiter of concurrent
// reservations: there is no read before the write and nothing is cached.
package main

import (
	"context"
	"encoding/json"
	"errors"
	"log"
	"net/http"
	"os"
	"os/signal"
	"runtime"
	"syscall"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"
)

const schema = `CREATE TABLE IF NOT EXISTS items (
	sku   text    PRIMARY KEY,
	stock integer NOT NULL CHECK (stock >= 0)
)`

type server struct {
	db *pgxpool.Pool
}

func main() {
	if err := run(); err != nil {
		log.Fatal(err)
	}
}

func run() error {
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()

	cfg, err := pgxpool.ParseConfig(os.Getenv("DATABASE_URL"))
	if err != nil {
		return err
	}
	// Each statement is a short index update that is CPU-bound in Postgres,
	// which shares this machine's cores with us. A few connections per core
	// keep it busy while requests wait on row locks or the WAL flush; more
	// would only add contention.
	cfg.MaxConns = int32(4 * runtime.GOMAXPROCS(0))
	db, err := pgxpool.NewWithConfig(ctx, cfg)
	if err != nil {
		return err
	}
	defer db.Close()
	if _, err := db.Exec(ctx, schema); err != nil {
		return err
	}

	s := &server{db: db}
	mux := http.NewServeMux()
	mux.HandleFunc("GET /health", s.health)
	mux.HandleFunc("PUT /items/{sku}", s.setStock)
	mux.HandleFunc("POST /items/{sku}/reserve", s.reserve)

	srv := &http.Server{
		Addr:              ":" + os.Getenv("PORT"),
		Handler:           mux,
		ReadHeaderTimeout: 5 * time.Second,
	}
	errc := make(chan error, 1)
	go func() { errc <- srv.ListenAndServe() }()

	select {
	case err := <-errc:
		return err
	case <-ctx.Done():
	}
	shutdownCtx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	return srv.Shutdown(shutdownCtx)
}

func (s *server) health(w http.ResponseWriter, r *http.Request) {
	if err := s.db.Ping(r.Context()); err != nil {
		http.Error(w, err.Error(), http.StatusServiceUnavailable)
		return
	}
	w.WriteHeader(http.StatusOK)
}

func (s *server) setStock(w http.ResponseWriter, r *http.Request) {
	var body struct {
		Stock *int32 `json:"stock"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil || body.Stock == nil || *body.Stock < 0 {
		http.Error(w, "stock must be a non-negative integer", http.StatusBadRequest)
		return
	}
	_, err := s.db.Exec(r.Context(),
		`INSERT INTO items (sku, stock) VALUES ($1, $2)
		 ON CONFLICT (sku) DO UPDATE SET stock = EXCLUDED.stock`,
		r.PathValue("sku"), *body.Stock)
	if err != nil {
		internalError(w, err)
		return
	}
	writeJSON(w, map[string]int32{"stock": *body.Stock})
}

func (s *server) reserve(w http.ResponseWriter, r *http.Request) {
	var body struct {
		Quantity int32 `json:"quantity"`
	}
	// A non-positive quantity would add stock rather than reserve it.
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil || body.Quantity <= 0 {
		http.Error(w, "quantity must be a positive integer", http.StatusBadRequest)
		return
	}
	var remaining int32
	err := s.db.QueryRow(r.Context(),
		`UPDATE items SET stock = stock - $2 WHERE sku = $1 AND stock >= $2 RETURNING stock`,
		r.PathValue("sku"), body.Quantity).Scan(&remaining)
	switch {
	case errors.Is(err, pgx.ErrNoRows):
		http.Error(w, "insufficient stock", http.StatusConflict)
	case err != nil:
		internalError(w, err)
	default:
		writeJSON(w, map[string]int32{"remaining": remaining})
	}
}

func writeJSON(w http.ResponseWriter, v any) {
	w.Header().Set("Content-Type", "application/json")
	json.NewEncoder(w).Encode(v)
}

func internalError(w http.ResponseWriter, err error) {
	log.Print(err)
	http.Error(w, "internal error", http.StatusInternalServerError)
}
