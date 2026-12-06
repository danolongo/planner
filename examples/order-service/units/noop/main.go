// A server that does everything the order service does for a request except
// touch a store, so that timing it prices the `http` unit alone.
package main

import (
	"encoding/json"
	"log"
	"net/http"
	"os"
)

func main() {
	http.HandleFunc("PUT /orders/{key}", func(w http.ResponseWriter, r *http.Request) {
		var body json.RawMessage
		if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
			http.Error(w, err.Error(), http.StatusBadRequest)
			return
		}
		json.NewEncoder(w).Encode(map[string]int64{"id": 1})
	})
	log.Fatal(http.ListenAndServe(":"+os.Getenv("PORT"), nil))
}
