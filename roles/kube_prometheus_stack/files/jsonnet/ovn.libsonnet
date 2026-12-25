{
  prometheusAlerts+: {
    groups: [
      {
        name: 'ovn',
        rules: [
          {
            alert: 'OVNControllerContainerRestarted',
            expr: |||
              (
                max by (namespace, pod, container) (
                  increase(kube_pod_container_status_restarts_total{namespace="openstack", pod=~"ovn-controller-.*", container="controller"}[5m])
                )
                * on (namespace, pod) group_left (node)
                max by (namespace, pod, node) (
                  kube_pod_info{namespace="openstack", node!=""}
                )
              ) > 0
            |||,
            'for': '2m',
            labels: { severity: 'critical' },
            annotations: {
              summary: 'OVN controller: container restart may have delayed network changes on a node',
              description: 'Container {{ $labels.container }} in pod {{ $labels.pod }} on node {{ $labels.node }} restarted {{ printf "%.0f" $value }} time(s) in the last 5 minutes (threshold: any restart). Network changes on this node were not applied while the container was down. If it is a gateway node, check router failover. Normal behavior is no restarts.',
              runbook_url: 'https://vexxhost.github.io/atmosphere/admin/monitoring.html#ovncontrollercontainerrestarted',
            },
          },
        ],
      },
    ],
  },
}
