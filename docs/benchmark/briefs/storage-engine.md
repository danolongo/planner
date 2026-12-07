# What I need

I run the risk service at a small trading firm. It keeps positions and limits
in memory today and loses them when it restarts. I want a small key-value
store of our own that it can talk to on the same machine, so that state
survives. It must not lose data, and it has to be fast: the risk checks sit
in the order path, and we write a lot.

I do not want an existing storage engine underneath (no RocksDB, sled, LMDB,
SQLite or similar): owning the storage layer is the point. Other crates are
fine.

## Fixed, because our client already speaks it

- **Language:** Rust (stable, installed). The store is one directory with a
  `Cargo.toml`. It is built with `cargo build --release` and started as
  `target/release/kv`.
- **Environment:** `KV_PORT` is the TCP port to listen on (127.0.0.1).
  `KV_DIR` is the data directory. It may be empty or hold the store from a
  previous run. The server must not accept connections until it is ready to
  answer correctly.
- **Protocol:** binary frames over TCP, integers little-endian. A client may
  hold many connections and sends one request at a time on each.

  Request: `u32 length of the rest | u64 request id | u8 op | body`

  | op | name | body |
  |---|---|---|
  | 1 | PUT | `u16 key length, key, u32 value length, value` |
  | 2 | GET | `u16 key length, key` |
  | 3 | DEL | `u16 key length, key` |
  | 4 | MPUT | `u16 count`, then `count` times `u16 key length, key, u32 value length, value` |

  Response: `u32 length of the rest | u64 request id | u8 status | body`

  | status | meaning | body |
  |---|---|---|
  | 0 | OK | for GET: `u32 value length, value`; otherwise empty |
  | 1 | NOT_FOUND | empty (GET of a key that has no value) |
  | 2 | BAD_REQUEST | empty; the connection stays usable |
  | 3 | ERROR | empty |

  DEL answers OK whether or not the key existed. MPUT sets several keys.
- **Machine:** this one. It is also where it will run in production.

I will test the result with my own hidden tests.
