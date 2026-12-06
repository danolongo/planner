# Latency in milliseconds of the Redis command given as arguments, sent by one
# client to $REDIS, as the JSON summary the probe reads.
redis-benchmark -u "$REDIS" -c 1 -n 100000 --csv "$@" | tail -n 1 | tr -d '"' |
  awk -F, '{printf "{\"mean\": %s, \"p50\": %s, \"p99\": %s}", $(NF-5), $(NF-3), $(NF-1)}'
