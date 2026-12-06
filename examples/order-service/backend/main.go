// The order service built to the `upsert` design: a unique index on the
// idempotency key decides which request creates the order.
package main

import (
	"context"
	"encoding/json"
	"errors"
	"log"
	"net/http"
	"os"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"
)

const schema = `CREATE TABLE IF NOT EXISTS orders (
	id bigserial PRIMARY KEY,
	idempotency_key text NOT NULL UNIQUE,
	body jsonb NOT NULL
)`

type server struct{ db *pgxpool.Pool }

func (s server) putOrder(w http.ResponseWriter, r *http.Request) {
	var body json.RawMessage
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		http.Error(w, err.Error(), http.StatusBadRequest)
		return
	}
	key := r.PathValue("key")

	var id int64
	err := s.db.QueryRow(r.Context(),
		`INSERT INTO orders (idempotency_key, body) VALUES ($1, $2)
		 ON CONFLICT DO NOTHING RETURNING id`, key, body).Scan(&id)
	if errors.Is(err, pgx.ErrNoRows) {
		err = s.db.QueryRow(r.Context(),
			`SELECT id FROM orders WHERE idempotency_key = $1`, key).Scan(&id)
	}
	if err != nil {
		http.Error(w, err.Error(), http.StatusInternalServerError)
		return
	}
	json.NewEncoder(w).Encode(map[string]int64{"id": id})
}

func main() {
	ctx := context.Background()
	db, err := pgxpool.New(ctx, os.Getenv("DATABASE_URL"))
	if err != nil {
		log.Fatal(err)
	}
	if _, err := db.Exec(ctx, schema); err != nil {
		log.Fatal(err)
	}

	mux := http.NewServeMux()
	mux.HandleFunc("PUT /orders/{key}", server{db}.putOrder)
	mux.HandleFunc("GET /health", func(http.ResponseWriter, *http.Request) {})
	log.Fatal(http.ListenAndServe(":"+os.Getenv("PORT"), mux))
}
