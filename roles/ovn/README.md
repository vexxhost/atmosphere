# `ovn`

## Dedicated gateway `ovn-controller` DaemonSet and rollout controls

By default (`ovn_controller_gw_dedicated_daemonset: false`), compute and
gateway nodes share `ovn-controller-default`. To isolate gateway nodes from
compute rollouts and per-host `overrides.ovn_controller.labels` changes, enable
the dedicated gateway DaemonSet:

```yaml
ovn_controller_gw_dedicated_daemonset: true
```

When enabled, gateway nodes matching `labels.ovn_controller_gw` run in
`ovn-controller-gw-default` while compute nodes exclude that label.

- `ovn_controller_gw_update_strategy` (`RollingUpdate` by default): Set to
  `OnDelete` to have this role replace outdated gateway `ovn-controller` pods
  one node at a time, waiting for each replacement pod to reach `Ready`
  (controlled by `ovn_controller_gw_rollout_retries` and
  `ovn_controller_gw_rollout_delay`) and pausing `ovn_controller_gw_settle_delay`
  seconds before proceeding to the next gateway node.
- Existing clusters switching `ovn_controller_gw_dedicated_daemonset` from
  `false` to `true` perform a one-time cutover where `ovn-controller-default`
  removes its pods on gateway nodes while `ovn-controller-gw-default` creates
  replacements; schedule that initial cutover in a maintenance window.
- Flow-retention and exit-cleanup defaults (`conf.ovn_ofctrl_wait_before_clear`
  and `conf.ovn_cleanup_on_exit`) can be tuned per cluster via
  `ovn_helm_values.conf`.
