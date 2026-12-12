#!/bin/bash
set -eu -o pipefail

# Helm can run the hook before the StatefulSet controller observes the upgrade.
rolled_out() {
  local generation observed revision updated ready
  local fields='{.metadata.generation} {.status.observedGeneration} {.status.currentRevision} {.status.updateRevision} {.status.readyReplicas}'
  read -r generation observed revision updated ready <<< "$(kubectl get statefulset "$1" -o jsonpath="$fields")"
  [[ $generation == "$observed" && -n $revision && $revision == "$updated" && $ready == "$2" ]]
}

# Re-read every member after each proposal. A successful appctl response only
# means that the leader has initiated the change, not that it has committed.
converged() {
  local db=$1 replicas=$2 target=$3 database=OVN_Southbound
  local i pod status timer current='' leader='' next probe
  local ctl=(ovs-appctl -T 5 -t "/var/run/ovn/ovn${db}_db.ctl")
  if [[ $db == nb ]]; then database=OVN_Northbound; fi

  for ((i=0; i<replicas; i++)); do
    pod="ovn-ovsdb-$db-$i"
    status=$(kubectl exec "$pod" -c ovsdb -- "${ctl[@]}" cluster/status "$database") || return 1
    timer=$(awk '/^Election timer:/ {print $3}' <<< "$status")
    [[ $timer =~ ^[1-9][0-9]*$ && $timer == "${current:-$timer}" ]] || return 1
    current=$timer
    case $(awk '/^Role:/ {print $2}' <<< "$status") in
      leader) [[ -z $leader ]] || return 1; leader=$pod ;;
      follower) ;;
      *) return 1 ;;
    esac
  done
  [[ -n $leader ]] || return 1

  if [[ $current != "$target" ]]; then
    next=$((target < current * 2 ? target : current * 2))
    echo "$database on $leader: $current -> $next ms"
    kubectl exec "$leader" -c ovsdb -- "${ctl[@]}" cluster/change-election-timer "$database" "$next" || return 1
    return 1
  fi

  if [[ $db == nb ]]; then
    local nbctl=(kubectl exec "$leader" -c ovsdb -- ovn-nbctl --timeout=5)
    probe=$("${nbctl[@]}" --if-exists get NB_Global . options:northd_probe_interval) || return 1
    if [[ ${probe//\"/} != '{{ .Values.conf.ovn_northd_probe_interval }}' ]]; then
      "${nbctl[@]}" set NB_Global . options:northd_probe_interval={{ .Values.conf.ovn_northd_probe_interval }} || return 1
      return 1
    fi
  fi
  echo "$database: verified $target ms on $replicas members"
}

reconcile() {
  echo "Waiting for ovn-ovsdb-$1 rollout"
  until rolled_out "ovn-ovsdb-$1" "$2"; do sleep 3; done
  until converged "$@"; do sleep 2; done
}
