====================================================
Horizontal Pod Autoscaling and Resource Sizing (HPA)
====================================================

Atmosphere deploys Kubernetes Metrics Server and enables native Helm
``HorizontalPodAutoscaler`` (``autoscaling/v2``) objects along with container
CPU and memory resource requests and memory limits across all OpenStack
control-plane services by default.

Replica Defaults
================

HPA-managed OpenStack services inherit the chart defaults of
``minReplicas: 2``, ``maxReplicas: 8`` (core APIs such as ``keystone-api``,
``nova-api-osapi``, ``placement-api``, ``neutron-server``, ``heat-api``, and
``horizon``) or ``maxReplicas: 6`` (secondary APIs and RPC workers), and a
``70%`` average CPU utilization target. Non-autoscaled and quorum-based
services (such as OVN OVSDB RAFT clusters) remain at ``3`` replicas.

Resource Requests and Limits
============================

Every OpenStack service role enables ``pod.resources.enabled: true`` with:

* **CPU requests** calibrated for smooth HPA ``averageUtilization`` scaling
  without over-allocating single-node all-in-one or small control-plane hosts.
* **No CPU limits** (``limits.cpu`` omitted / ``null``) so bursty WSGI and RPC
  workers are never CFS-throttled while HPA provisions additional replicas.
* **Memory requests and generous memory limits** sized from live baseline and
  load-test profiling at production worker counts so pods are protected against
  runaway leaks without risking out-of-memory kills during bursts.

Customizing Autoscaling
=======================

All HPA settings are configured via standard ``<service>_helm_values``
overrides under ``pod.autoscaling.<component>`` (or ``hpa`` for CoreDNS):

.. code-block:: yaml

   nova_helm_values:
     pod:
       autoscaling:
         osapi:
           minReplicas: 3
           maxReplicas: 12
         conductor:
           enabled: false

For single-node all-in-one deployments, override
``pod.autoscaling.<component>.minReplicas: 1`` alongside
``pod.replicas.<component>: 1`` (and ``coredns_helm_values.hpa.minReplicas: 1``
for CoreDNS).

Setting ``pod.autoscaling.<component>.enabled: false`` cleanly removes the
corresponding ``HorizontalPodAutoscaler`` resource and restores static
``pod.replicas.<component>`` management on the next playbook run.

Scaling Behavior
================

By default (configured in the OpenStack-Helm charts under ``pod.autoscaling``):

* **Scale-up** uses ``stabilizationWindowSeconds: 60`` and scales by up to
  ``100%`` or ``2`` pods per ``60s`` (whichever is greater) so transient
  health-probe or cold-start CPU spikes are filtered out while sustained API or
  Heat orchestration bursts are absorbed promptly.
* **Scale-down** uses ``stabilizationWindowSeconds: 300`` (5 minutes) and
  removes at most ``1`` pod per ``60s`` to avoid flapping and allow warm worker
  pools to drain cleanly.

Zero-Drop Graceful Scale-Down
=============================

All uWSGI-based OpenStack API charts enable ``uwsgi-shutdown-manager`` as PID 1
with a ``105s`` termination grace period. When Kubernetes terminates a Pod
during HPA scale-down or rolling updates, ``uwsgi-shutdown-manager`` polls the
local uWSGI stats server (``127.0.0.1:1717``) until traffic and in-flight
workers drain cleanly before forwarding ``SIGTERM`` to uWSGI, preventing
connection resets and ``HTTP 502`` errors during ``EndpointSlice`` propagation.

Downstream Connection Budgets
=============================

Atmosphere sizes Percona XtraDB Cluster and HAProxy with
``max_connections = 8192`` and Memcached with ``max_connections = 8192``.
With moderate per-pod worker counts (``4`` workers per API/RPC pod), default
OpenStack ``max_pool_size = 5``, and the default ``maxReplicas`` ceilings
(``8`` for core APIs and ``6`` for secondary APIs and RPC workers), worst-case
steady-state database pool usage even if every service simultaneously scales
to ``maxReplicas`` remains under ``50%`` of ``8192`` connections (``~3,500``
pooled connections), preserving generous headroom for transient
``max_overflow`` spikes, Horizon, Keycloak, and maintenance jobs while keeping
per-pod memory requests aligned with actual baseline RSS so ``kube-scheduler``
never overcommits controller memory during autoscaling bursts.

If you raise ``maxReplicas`` or per-pod worker counts significantly, increase
Percona XtraDB Cluster ``max_connections``, HAProxy ``maxconn``, and Memcached
``max_connections`` accordingly.
