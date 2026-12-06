
## order-service

### unit mean prices, µs: median (min–max) over rounds; ratio to local

| unit | local | small | tiny | small/local | tiny/local |
|---|---|---|---|---|---|
| http | 303 (299–310) | 271 (255–286) | 189 (174–208) | 0.89 | 0.63 |
| pgRead | 79 (78–80) | 82 (76–84) | 34 (34–36) | 1.04 | 0.44 |
| pgCommit | 259 (246–356) | 289 (276–306) | 234 (210–301) | 1.12 | 0.90 |
| pgConflict | 90 (84–96) | 95 (88–98) | 46 (46–48) | 1.06 | 0.52 |
| redisGet | 37 (36–37) | 38 (37–38) | 6 (5–6) | 1.01 | 0.16 |
| redisSet | 38 (38–39) | 38 (36–39) | 6 (5–6) | 0.99 | 0.14 |

### unit p99 prices, µs

| unit | local | small | tiny |
|---|---|---|---|
| http | 515 (498–554) | 494 (446–531) | 444 (392–590) |
| pgRead | 136 (136–150) | 153 (123–275) | 83 (80–86) |
| pgCommit | 655 (590–834) | 689 (653–820) | 576 (509–1259) |
| pgConflict | 511 (433–590) | 611 (539–643) | 443 (407–512) |
| redisGet | 71 (63–71) | 67 (63–79) | 23 (23–31) |
| redisSet | 71 (71–71) | 67 (63–71) | 23 (23–23) |

steal %: {'local': [0.3, 0.3, 0.2, 0.3], 'small': [0.2, 0.3, 0.3, 0.2], 'tiny': [0.2, 0.2, 0.2, 0.2]}

### predictions and measurements

**local**
- own prices: order per round: upsert > cacheFirst; upsert > cacheFirst; upsert > cacheFirst; upsert > cacheFirst
  - cacheFirst: p99BoundNs ms 1.34 (1.22–1.48), meanNs ms 0.61 (0.59–0.69), meets [True, True, True, True]
  - upsert: p99BoundNs ms 1.21 (1.09–1.34), meanNs ms 0.56 (0.54–0.64), meets [True, True, True, True]
- measured: suite passed [True, True, True, True]
  - mean ms 1.05 (0.88–1.29)
  - p50 ms 0.90 (0.83–0.98)
  - p99 ms 2.81 (2.15–3.91)
  - throughput/s 500 (500–500)

**small**
- own prices: order per round: upsert > cacheFirst; upsert > cacheFirst; upsert > cacheFirst; upsert > cacheFirst
  - cacheFirst: p99BoundNs ms 1.32 (1.23–1.49), meanNs ms 0.60 (0.57–0.63), meets [True, True, True, True]
  - upsert: p99BoundNs ms 1.26 (1.11–1.45), meanNs ms 0.55 (0.52–0.58), meets [True, True, True, True]
- local prices: order per round: upsert > cacheFirst; upsert > cacheFirst; upsert > cacheFirst; upsert > cacheFirst
  - cacheFirst: p99BoundNs ms 1.34 (1.22–1.48), meanNs ms 0.61 (0.59–0.69), meets [True, True, True, True]
  - upsert: p99BoundNs ms 1.21 (1.09–1.34), meanNs ms 0.56 (0.54–0.64), meets [True, True, True, True]
- measured: suite passed [True, True, True, True]
  - mean ms 1.09 (0.92–1.29)
  - p50 ms 0.98 (0.89–1.03)
  - p99 ms 2.87 (1.98–6.40)
  - throughput/s 500 (500–500)

**tiny**
- own prices: order per round: upsert > cacheFirst; upsert > cacheFirst; upsert > cacheFirst; upsert > cacheFirst
  - cacheFirst: p99BoundNs ms 1.05 (0.99–1.90), meanNs ms 0.41 (0.38–0.49), meets [True, True, True, True]
  - upsert: p99BoundNs ms 1.00 (0.94–1.85), meanNs ms 0.41 (0.37–0.49), meets [True, True, True, True]
- local prices: order per round: upsert > cacheFirst; upsert > cacheFirst; upsert > cacheFirst; upsert > cacheFirst
  - cacheFirst: p99BoundNs ms 1.34 (1.22–1.48), meanNs ms 0.61 (0.59–0.69), meets [True, True, True, True]
  - upsert: p99BoundNs ms 1.21 (1.09–1.34), meanNs ms 0.56 (0.54–0.64), meets [True, True, True, True]
- measured: suite passed [True, True, True, True]
  - mean ms 0.93 (0.91–1.01)
  - p50 ms 0.85 (0.80–0.91)
  - p99 ms 3.09 (2.75–3.87)
  - throughput/s 500 (500–500)


## inventory

### unit mean prices, µs: median (min–max) over rounds; ratio to local

| unit | local | small | tiny | small/local | tiny/local |
|---|---|---|---|---|---|
| http | 269 (252–285) | 241 (229–244) | 214 (206–222) | 0.90 | 0.80 |
| pgRead | 59 (58–62) | 61 (58–63) | 20 (19–21) | 1.02 | 0.34 |
| pgCommit | 250 (218–271) | 261 (241–278) | 204 (196–212) | 1.04 | 0.82 |
| pgRefused | 61 (59–62) | 62 (59–63) | 21 (20–23) | 1.02 | 0.35 |
| redisGet | 38 (37–39) | 38 (37–39) | 5 (5–6) | 1.00 | 0.13 |
| redisSet | 38 (37–38) | 39 (38–39) | 6 (5–6) | 1.03 | 0.14 |
| redisScript | 42 (40–43) | 42 (42–43) | 13 (13–13) | 1.00 | 0.31 |

### unit p99 prices, µs

| unit | local | small | tiny |
|---|---|---|---|
| http | 495 (455–579) | 532 (487–577) | 658 (593–756) |
| pgRead | 98 (97–108) | 110 (100–144) | 50 (46–52) |
| pgCommit | 618 (550–721) | 706 (619–782) | 564 (505–643) |
| pgRefused | 106 (99–126) | 104 (96–117) | 52 (46–66) |
| redisGet | 71 (71–79) | 75 (71–79) | 23 (23–23) |
| redisSet | 71 (71–71) | 71 (71–71) | 23 (23–23) |
| redisScript | 79 (71–87) | 79 (79–87) | 31 (31–39) |

steal %: {'local': [0.3, 0.2, 0.3, 0.3], 'small': [0.2, 0.3, 0.2, 0.2], 'tiny': [0.2, 0.2, 0.1, 0.2]}

### predictions and measurements

**local**
- own prices: order per round: conditionalUpdate > soldOutFlag; conditionalUpdate > soldOutFlag; conditionalUpdate > soldOutFlag; conditionalUpdate > soldOutFlag
  - conditionalUpdate: capacity/s 8348 (7775–9117), limit ['cores'], meets [True, True, True, True]
  - soldOutFlag: capacity/s 7912 (7413–8611), limit ['cores'], meets [True, True, True, True]
- measured: suite passed [True, True, True, True]
  - mean ms 0.84 (0.78–0.89)
  - p50 ms 0.77 (0.74–0.84)
  - p99 ms 2.31 (2.02–3.23)
  - throughput/s 1200 (1200–1200)

**small**
- own prices: order per round: conditionalUpdate > soldOutFlag; conditionalUpdate > soldOutFlag; conditionalUpdate > soldOutFlag; conditionalUpdate > soldOutFlag
  - conditionalUpdate: capacity/s 4304 (4225–4612), limit ['cores'], meets [True, True, True, True]
  - soldOutFlag: capacity/s 4076 (4008–4359), limit ['cores'], meets [True, True, True, True]
- local prices: order per round: conditionalUpdate > soldOutFlag; conditionalUpdate > soldOutFlag; conditionalUpdate > soldOutFlag; conditionalUpdate > soldOutFlag
  - conditionalUpdate: capacity/s 4174 (3887–4558), limit ['cores'], meets [True, True, True, True]
  - soldOutFlag: capacity/s 3956 (3706–4305), limit ['cores'], meets [True, True, True, True]
- measured: suite passed [True, True, True, True]
  - mean ms 0.92 (0.83–0.93)
  - p50 ms 0.85 (0.77–0.87)
  - p99 ms 3.13 (2.79–3.45)
  - throughput/s 1200 (1200–1200)

**tiny**
- own prices: order per round: conditionalUpdate > soldOutFlag; conditionalUpdate > soldOutFlag; conditionalUpdate > soldOutFlag; conditionalUpdate > soldOutFlag
  - conditionalUpdate: capacity/s 2620 (2563–2674), limit ['cores'], meets [True, True, True, True]
  - soldOutFlag: capacity/s 2611 (2558–2671), limit ['cores'], meets [True, True, True, True]
- local prices: order per round: conditionalUpdate > soldOutFlag; conditionalUpdate > soldOutFlag; conditionalUpdate > soldOutFlag; conditionalUpdate > soldOutFlag
  - conditionalUpdate: capacity/s 2086 (1943–2279), limit ['cores'], meets [True, True, True, True]
  - soldOutFlag: capacity/s 1978 (1853–2152), limit ['cores'], meets [True, True, True, True]
- measured: suite passed [True, True, True, True]
  - mean ms 1.04 (0.98–1.22)
  - p50 ms 0.80 (0.76–0.84)
  - p99 ms 7.64 (5.34–9.83)
  - throughput/s 1200 (1200–1200)


## catalog

### unit mean prices, µs: median (min–max) over rounds; ratio to local

| unit | local | small | tiny | small/local | tiny/local |
|---|---|---|---|---|---|
| http | 248 (238–270) | 212 (190–221) | 217 (200–235) | 0.86 | 0.88 |
| pgRead | 80 (75–81) | 78 (75–85) | 33 (32–34) | 0.98 | 0.41 |
| pgUpsert | 288 (249–322) | 327 (270–415) | 230 (211–267) | 1.14 | 0.80 |
| redisGet | 38 (36–38) | 37 (34–38) | 5 (5–6) | 0.99 | 0.13 |
| redisSet | 38 (37–39) | 38 (38–38) | 5 (5–5) | 1.00 | 0.13 |
| redisClaim | 39 (37–39) | 38 (37–38) | 5 (5–6) | 0.96 | 0.13 |
| redisFill | 42 (40–43) | 42 (40–42) | 13 (12–13) | 0.99 | 0.31 |
| redisDel | 38 (35–39) | 38 (36–39) | 5 (5–5) | 1.00 | 0.13 |

### unit p99 prices, µs

| unit | local | small | tiny |
|---|---|---|---|
| http | 529 (518–588) | 593 (515–1073) | 769 (709–1221) |
| pgRead | 144 (125–150) | 138 (122–159) | 75 (69–88) |
| pgUpsert | 670 (546–766) | 779 (659–1096) | 597 (490–1005) |
| redisGet | 67 (63–71) | 67 (63–71) | 23 (23–23) |
| redisSet | 71 (71–71) | 71 (71–71) | 23 (23–31) |
| redisClaim | 71 (63–79) | 71 (63–71) | 23 (23–23) |
| redisFill | 83 (71–87) | 79 (79–79) | 31 (31–31) |
| redisDel | 71 (63–71) | 71 (63–71) | 23 (15–23) |

steal %: {'local': [0.2, 0.3, 0.3, 0.3], 'small': [0.3, 0.3, 0.3, 0.2], 'tiny': [0.1, 0.2, 0.1, 0.1]}

### predictions and measurements

**local**
- own prices: order per round: noCache > leaseFlush; noCache > leaseFlush; noCache > leaseFlush; noCache > leaseFlush
  - leaseFlush: p99BoundNs ms 1.26 (1.20–1.37), meanAtRateNs ms 0.31 (0.30–0.33), meets [True, True, True, True]
  - noCache: p99BoundNs ms 1.19 (1.13–1.30), meanAtRateNs ms 0.35 (0.33–0.37), meets [True, True, True, True]
- measured: suite passed [True, True, True, True]
  - mean ms 0.43 (0.38–0.43)
  - p50 ms 0.36 (0.33–0.37)
  - p99 ms 1.43 (1.13–1.53)
  - throughput/s 2000 (2000–2000)

**small**
- own prices: order per round: noCache > leaseFlush; noCache > leaseFlush; noCache > leaseFlush; noCache > leaseFlush
  - leaseFlush: p99BoundNs ms 1.57 (1.24–1.98), meanAtRateNs ms 0.27 (0.25–0.28), meets [True, True, True, True]
  - noCache: p99BoundNs ms 1.50 (1.17–1.91), meanAtRateNs ms 0.32 (0.28–0.32), meets [True, True, True, True]
- local prices: order per round: noCache > leaseFlush; noCache > leaseFlush; noCache > leaseFlush; noCache > leaseFlush
  - leaseFlush: p99BoundNs ms 1.26 (1.20–1.37), meanAtRateNs ms 0.31 (0.30–0.33), meets [True, True, True, True]
  - noCache: p99BoundNs ms 1.19 (1.13–1.30), meanAtRateNs ms 0.35 (0.33–0.37), meets [True, True, True, True]
- measured: suite passed [True, True, True, True]
  - mean ms 0.43 (0.42–0.43)
  - p50 ms 0.33 (0.31–0.34)
  - p99 ms 1.75 (1.58–2.57)
  - throughput/s 2000 (2000–2000)

**tiny**
- own prices: order per round: noCache > leaseFlush; noCache > leaseFlush; noCache > leaseFlush; noCache > leaseFlush
  - leaseFlush: p99BoundNs ms 1.61 (1.24–1.77), meanAtRateNs ms 0.23 (0.22–0.25), meets [True, True, True, True]
  - noCache: p99BoundNs ms 1.59 (1.22–1.75), meanAtRateNs ms 0.26 (0.24–0.27), meets [True, True, True, True]
- local prices: order per round: noCache > leaseFlush; noCache > leaseFlush; noCache > leaseFlush; noCache > leaseFlush
  - leaseFlush: p99BoundNs ms 1.26 (1.20–1.37), meanAtRateNs ms 0.31 (0.30–0.33), meets [True, True, True, True]
  - noCache: p99BoundNs ms 1.19 (1.13–1.30), meanAtRateNs ms 0.35 (0.33–0.37), meets [True, True, True, True]
- measured: suite passed [True, True, True, True]
  - mean ms 0.46 (0.44–0.49)
  - p50 ms 0.30 (0.30–0.33)
  - p99 ms 3.19 (2.74–4.95)
  - throughput/s 2000 (2000–2000)

