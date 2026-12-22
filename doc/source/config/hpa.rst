====================================================
Horizontal Pod Autoscaling and Resource Sizing (HPA)
====================================================

Atmosphere deploys Kubernetes Metrics Server and configures
``HorizontalPodAutoscaler`` (``autoscaling/v2``) objects and container CPU and
memory resource requests and memory limits across all OpenStack control-plane
services by default.

Dynamic Replica Defaults
========================

Instead of hard-coding static ``3``-replica deployments for production and
overriding every service to ``1`` for all-in-one deployments, Atmosphere sizes
minimum replicas dynamically from the ``controllers`` inventory group:

* **Single-controller (all-in-one):** ``atmosphere_openstack_min_replicas``
  evaluates to ``1`` (and ``atmosphere_openstack_quorum_replicas`` to ``1``).
* **Multi-controller (production HA):** ``atmosphere_openstack_min_replicas``
  evaluates to ``2`` (maintaining N+1 availability with lower idle memory and
  connection footprint while HPA absorbs traffic bursts), while quorum-based
  services such as OVN OVSDB RAFT clusters remain at ``3``
  (``atmosphere_openstack_quorum_replicas``).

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

Global Configuration
====================

All defaults live in ``roles/defaults/defaults/main.yml`` and can be overridden
in your inventory ``group_vars``:

.. code-block:: yaml

   # Disable HPA and Metrics Server globally (not recommended for production).
   atmosphere_hpa_enabled: true

   # Override the default minimum replicas for HPA-managed OpenStack services.
   atmosphere_openstack_min_replicas: 2

   # Override the default maximum replicas for core OpenStack API services.
   atmosphere_hpa_max_replicas: 8

   # Target average CPU utilization percentage for all OpenStack HPAs.
   atmosphere_hpa_cpu_utilization: 70

Per-Service Configuration
=========================

Each OpenStack role exposes per-service HPA variables (for example,
``keystone_hpa_enabled``, ``keystone_hpa_min_replicas``,
``keystone_hpa_max_replicas``, ``keystone_hpa_cpu_utilization``, or for
multi-component roles such as Nova: ``nova_hpa_enabled``,
``nova_osapi_hpa_min_replicas``, ``nova_osapi_hpa_max_replicas``,
``nova_conductor_hpa_max_replicas``, and so on).

Setting ``<service>_hpa_enabled: false`` cleanly removes the corresponding
``HorizontalPodAutoscaler`` resource on the next playbook run.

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
with a ``105s`` termination grace period (``180s`` on Nova). When Kubernetes
terminates a Pod during HPA scale-down or rolling updates,
``uwsgi-shutdown-manager`` polls the local uWSGI stats server (``127.0.0.1:1717``)
until traffic and in-flight workers drain cleanly before forwarding ``SIGTERM`` to
uWSGI, preventing connection resets and ``HTTP 502`` errors during
``EndpointSlice`` propagation.

Downstream Connection Budgets
=============================

Atmosphere sizes Percona XtraDB Cluster and HAProxy with
``max_connections = 8192`` and Memcached with ``max_connections = 8192``.
With moderate per-pod worker counts (``4`` workers per API/RPC pod), default
OpenStack ``max_pool_size = 5``, and the default ``maxReplicas`` ceilings
(``8`` for core APIs such as ``keystone-api``, ``nova-api-osapi``,
``placement-api``, ``neutron-server``, ``heat-api`` and ``6`` for secondary
APIs and RPC workers), worst-case steady-state database pool usage even if
every service simultaneously scales to ``maxReplicas`` remains under ``50%``
of ``8192`` connections (``~3,500`` pooled connections), preserving generous
headroom for transient ``max_overflow`` spikes, Horizon, Keycloak, and
maintenance jobs while keeping per-pod memory requests aligned with actual
baseline RSS so ``kube-scheduler`` never overcommits controller memory during
autoscaling bursts.

If you raise ``maxReplicas`` or per-pod worker counts significantly, increase
Percona XtraDB Cluster ``max_connections``, HAProxy ``maxconn``, and Memcached
``max_connections`` accordingly.
