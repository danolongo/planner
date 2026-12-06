// A server that does everything the catalog does for a read except touch a
// store, so that timing it prices the `http` unit alone.
package main

import (
	"encoding/json"
	"log"
	"net/http"
	"os"
)

func main() {
	http.HandleFunc("GET /products/{id}", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(map[string]int64{"price": 1})
	})
	log.Fatal(http.ListenAndServe(":"+os.Getenv("PORT"), nil))
}
