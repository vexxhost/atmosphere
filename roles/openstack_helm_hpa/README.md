# OpenStack-Helm HPA

This role manages a Kubernetes `HorizontalPodAutoscaler` (`autoscaling/v2`) for
a stateless OpenStack control-plane Deployment or StatefulSet deployed by an
Atmosphere role.

## Defaults

See `defaults/main.yml` for all configurable variables, including:

- `openstack_helm_hpa_enabled`: Enable or remove the HPA (defaults to
  `atmosphere_hpa_enabled`).
- `openstack_helm_hpa_target_kind`: Target workload kind (`Deployment` or
  `StatefulSet`).
- `openstack_helm_hpa_target_name`: Target workload name.
- `openstack_helm_hpa_min_replicas`: Minimum replicas (defaults to `1` on
  single-controller AIO deployments and `2` on multi-controller deployments).
- `openstack_helm_hpa_max_replicas`: Maximum replicas.
- `openstack_helm_hpa_cpu_utilization`: Target average CPU utilization
  percentage.
- `openstack_helm_hpa_behavior`: Scale-up and scale-down stabilization windows
  and rate limits.
