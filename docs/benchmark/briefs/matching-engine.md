# What I need

I run the technology at a small trading firm. Our desks trade against each
other through an internal crossing engine, and the one we have is a tangle
nobody wants to touch. I want a new one, small and our own: a matching
engine for limit orders that our order gateway talks to on the same machine.

Write it in Rust. Do not use an existing matching engine, database or
storage library; the point is that we understand all of it. Ordinary crates
(checksums, collections, an async runtime if you want one) are fine.

`cargo build --release` must produce `target/release/me`. It reads two
environment variables: `ME_PORT`, the TCP port to listen on at 127.0.0.1,
and `ME_DIR`, a directory it may use for whatever files it needs. The
directory is empty at the start of a trading day.

## Matching

Each symbol has its own book. Orders are limit orders: a side, a price and a
quantity. An incoming order trades against the best-priced resting orders on
the other side while its price allows, oldest first at each price
(price-time priority), and each trade happens at the resting order's price.
What is left of a GTC order then rests in the book; what is left of an IOC
order is dropped.

## Protocol

Binary, little-endian. The gateway holds several connections open and may
send many requests on one connection without waiting for answers; answers
on a connection come back in the order its requests were sent.

Request: `u32 length | u64 request_id | u8 op | body` (length counts
everything after itself).

| op | name | body |
|---|---|---|
| 1 | NEW | `u64 order_id, u16 symbol, u8 side (0 buy, 1 sell), u8 tif (0 GTC, 1 IOC), u32 price, u32 quantity` |
| 2 | CANCEL | `u16 symbol, u64 order_id` |
| 3 | QUERY | `u16 symbol, u64 order_id` |

Response: `u32 length | u64 request_id | u8 status | u64 seq | body`.

Status: 0 OK, 1 NOT_FOUND, 2 REJECTED, 3 ERROR.

`seq` numbers the NEWs and CANCELs of one symbol in the order the engine
executed them: 1, 2, 3 and so on, per symbol, with no gaps. A CANCEL that
finds nothing to cancel was still executed and has a number. A REJECTED
request and a QUERY carry 0.

| op | status | body |
|---|---|---|
| NEW | OK | `u32 resting` (quantity left in the book), `u16 n`, then n fills: `u64 resting_order_id, u32 price, u32 quantity`, in the order they traded |
| CANCEL | OK | `u32 cancelled` (the quantity taken out of the book) |
| CANCEL | NOT_FOUND | empty: no such order in the book (never seen, filled, or already cancelled) |
| QUERY | OK | `u8 state (0 open, 1 filled, 2 cancelled), u32 remaining` (quantity in the book; 0 unless open) |
| QUERY | NOT_FOUND | empty: the engine has never executed an order with this id on this symbol |
| any | REJECTED, ERROR | empty |

An IOC order that traded its whole quantity is filled; one with anything
dropped is cancelled. The gateway chooses order ids.
