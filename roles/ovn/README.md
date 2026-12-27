# `ovn`

Deploys and upgrades the OVN Helm chart (`ovn-ovsdb-nb`, `ovn-ovsdb-sb`,
`ovn-northd`, `ovn-controller`, and optional sidecars).

## Major Version Upgrades

When upgrading an existing cluster across OVN release series (for example,
`24.03` to `26.03`), the role automatically:

1. Runs preflight checks against the live OVN databases:
   - Verifies that zero `NB.Logical_Switch_Port` rows of `type=localnet` have
     `tag` set while `tag_request` is unset (protects VLAN provider networks
     against tag clearing in OVN `>= 26.03.2`).
   - Verifies that zero `SB.Encap` rows use `type=stt` (removed in OVN
     Southbound schema `21.8.0`).
2. Performs a two-stage rolling upgrade:
   - **Stage 1:** Upgrades `ovn-controller` (and `ovn_controller_kubectl`)
     while keeping `ovn-ovsdb-nb`, `ovn-ovsdb-sb`, and `ovn-northd` pinned to
     their running images, then waits for the `ovn-controller` DaemonSet
     rollout to finish across all nodes (controlled by
     `ovn_controller_rollout_retries` and `ovn_controller_rollout_delay`).
   - **Stage 2:** Runs the full Helm upgrade to roll `ovn-ovsdb-nb`,
     `ovn-ovsdb-sb` (triggering automatic Raft schema conversion), and
     `ovn-northd`.
