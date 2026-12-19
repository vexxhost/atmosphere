{
  prometheusAlerts+: {
    groups: [
      {
        name: 'pxc',
        rules: [
          {
            alert: 'MySQLGaleraWriteStall',
            expr: |||
              max_over_time(mysql_global_status_innodb_row_lock_current_waits{job="pxc"}[90s]) >= 50
              and
              rate(mysql_global_status_wsrep_flow_control_paused_ns{job="pxc"}[90s]) > 2e8
            |||,
            labels: { severity: 'P3' },
            annotations: {
              summary: 'Galera: database writes may time out',
              description: '{{ $labels.instance }} peaked at {{ $value }} concurrent row-lock waits (threshold 50) while flow control paused replication for over 20% of the last 90 seconds. Normally both are near zero.',
              runbook_url: 'https://vexxhost.github.io/atmosphere/admin/monitoring.html#mysqlgalerawritestall',
            },
          },
        ],
      },
    ],
  },
}
