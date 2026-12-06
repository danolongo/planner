// A server that does everything the inventory service does for a reservation
// except touch a store, so that timing it prices the `http` unit alone.
package main

import (
	"encoding/json"
	"log"
	"net/http"
	"os"
)

func main() {
	http.HandleFunc("POST /items/{sku}/reserve", func(w http.ResponseWriter, r *http.Request) {
		var body struct {
			Quantity int32 `json:"quantity"`
		}
		if err := json.NewDecoder(r.Body).Decode(&body); err != nil || body.Quantity <= 0 {
			http.Error(w, "quantity must be a positive integer", http.StatusBadRequest)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(map[string]int32{"remaining": 1})
	})
	log.Fatal(http.ListenAndServe(":"+os.Getenv("PORT"), nil))
}
