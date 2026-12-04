# envoy_gateway

This role deploys Envoy Gateway on Kubernetes control-plane nodes using a
host-networked Envoy Proxy DaemonSet and creates the default shared
``Gateway`` and ``ClientTrafficPolicy`` resources.

The Envoy proxy container runs as UID 0 with only ``NET_BIND_SERVICE`` so it
can bind ports 80 and 443 in the host network namespace on containerd. The
shutdown manager and the Envoy Gateway controller run as non-root users.
