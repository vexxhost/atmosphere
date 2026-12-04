# envoy_gateway

This role deploys Envoy Gateway on Kubernetes control-plane nodes using a
host-networked Envoy Proxy DaemonSet and creates the default shared
``Gateway`` and ``ClientTrafficPolicy`` resources.

The Envoy proxy container runs as UID 0 with only ``NET_BIND_SERVICE`` so it
can bind ports 80 and 443 in the host network namespace on containerd. The
shutdown manager and the Envoy Gateway controller run as non-root users.

The edge proxy selects an unused hot-restart base ID so it can share the host
network with Cilium Envoy. If you override
`atmosphere_envoy_gateway_proxy_spec.extraArgs`, include `--use-dynamic-base-id`
or specify a unique base ID for the edge proxy.
