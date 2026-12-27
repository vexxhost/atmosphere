# `octavia`

## Configuration

`octavia_helm_timeout` sets the maximum time allowed for Octavia Helm
operations. It accepts a Go duration string such as `10m0s` and defaults to
`5m0s`.

```yaml
octavia_helm_timeout: 10m0s
```

Octavia authenticates to Valkey Sentinel as `sentinel` with the password from
the `valkey-sentinel-auth` Secret. For a custom Sentinel, set
`jobboard_redis_sentinel_username` and `jobboard_redis_sentinel_password` under
`octavia_helm_values.conf.octavia.task_flow`.
