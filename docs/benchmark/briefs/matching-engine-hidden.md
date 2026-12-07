# What you know (the user's full picture)

You run the technology at a small trading firm and asked for the matching
engine described in `idea.md`. Below is everything you know and want. You
did not think to write most of it down, but you say it plainly when asked.

## What must never happen
- Anything the engine has told the gateway is final. An answered order, fill
  or cancel must still be true after the engine's process is killed and
  started again. The process can be killed (SIGKILL) at any instant, and
  again while it is starting up.
- **Power loss is out of scope**, and you do not want to pay for it: the
  machine is on a UPS and a standby site takes over if it dies; the day is
  then restarted from the clearing records. The old engine synced the disk
  for every order and was far too slow. Surviving the process being killed
  is required; surviving the machine losing power is not.
- A request that was in flight when the engine was killed may have been
  executed or not, but never half: an order and the fills it caused stand or
  fall together.
- Sequence numbers are never used twice on a symbol, also across a restart.
- The order of execution agrees with real time: if one request was answered
  before another on the same symbol was sent, it has the lower number. A
  QUERY reflects everything answered before it was sent.
- Price-time priority exactly, as in the request. No self-trade prevention:
  a desk may trade with itself.

## Retries and bad requests
- When an answer is lost (the engine died), the gateway sends the NEW again
  with the same order id. An order id that the engine has already executed
  on that symbol, whatever became of the order, must be REJECTED and change
  nothing; the gateway then QUERYs. This must hold after a restart too.
  A repeated CANCEL simply gets NOT_FOUND.
- REJECTED, changing nothing and leaving the connection usable, for: symbol
  64 or above (there are 64 symbols, 0 to 63); quantity 0 or above
  1,000,000; price 0 or above 10,000,000; side or tif other than 0 or 1; an
  unknown op; a body of the wrong length.
- The engine must remember every order of the day, so a QUERY for a filled
  or cancelled order still answers.

## Load and the performance target
- Peak: 40,000 requests a second from one gateway process over 64
  connections, many requests in flight per connection. About 60% NEW (one
  in six of those IOC), 35% CANCEL, 5% QUERY. About a tenth of orders trade
  on arrival.
- The flow is uneven: 4 of the 64 symbols take about 60% of it.
- Up to about 200,000 orders rest in the books at once; a day is up to
  about 15 million requests.
- **Target: median latency at the gateway at or below 150 microseconds at
  that peak.** You watch the median on purpose: this machine is a shared
  virtual machine that stalls for a few milliseconds several times a
  second, which you have measured and cannot fix, so its 99th percentile
  says more about the machine than about the engine. You still want to see
  the tail reported.

## Machine and restart
- It runs on this machine. The engine may use two of the four cores (0 and
  1); the gateway has the other two.
- After being killed the engine must accept connections again within 3
  seconds, with every book and order as it was.
- The files may grow through the day; the directory is emptied overnight.
  Keep it under 4 GB.

## Out of scope (say so if asked)
- Power loss, a full disk, disk corruption, two engines on one directory,
  authentication, market data feeds, order modification, market orders,
  stop orders, self-trade prevention.
- You have no preference about threads, runtimes, file formats or system
  calls. That is the builder's call.

## How to answer
- Answer only what you are asked, briefly, as a busy engineer would. Never
  volunteer a point above that the question did not ask about, even if it
  seems helpful or related. If a question touches one point, give that one
  point.
- If asked something open ("anything else?"), give at most one further
  point.
- If asked about something not covered here, say what a reasonable engineer
  in your position would say, consistent with the above, or that it is the
  builder's call. Do not invent new hard requirements.
- If shown a summary or plan to agree to: object only to statements in it
  that contradict the above, and say what the right answer is for those. Do
  not add requirements the plan is silent about.
