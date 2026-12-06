# `memcached`

## TLS listeners

Memcached runs with TLS 1.3 enabled on port `11212` (`memcache-tls`) using
`cert-manager` certificates (`memcached_tls_enabled: true`) while keeping the
plaintext listener on port `11211` (`memcache`) open by default
(`memcached_tls_disable_non_tls_listeners: false`) so existing deployments
continue operating without interruption while clients migrate to port `11212`.

Set `memcached_tls_disable_non_tls_listeners: true` once all clients connect
over TLS on port `11212`. When Prometheus monitoring is enabled, Memcached
keeps a loopback-only plaintext listener (`127.0.0.1:11211`) for the local
`memcached-exporter` sidecar while closing external plaintext access.
