# `loki`

This role installs and configures a simple instance of Loki that uses a
persistent volume to store the logs.

## Custom Alert Rules

Add custom Loki alerting or recording rules through `loki_alert_rules` so they
are merged alongside the built-in `loki-alerting-rules` ruleset inside the
`loki-alerting-rules` ConfigMap managed by the Loki Helm release:

```yaml
loki_alert_rules:
  custom-rules:
    groups:
      - name: custom-loki-rules
        rules:
          - alert: ExampleAlert
            expr: 'count_over_time({app="example"} |= "error" [5m]) > 0'
            for: 5m
            labels:
              severity: warning
            annotations:
              summary: !unsafe "Errors detected on {{ $labels.pod }}: {{ $value }}"
```

- Each key becomes a `<key>.yaml` file in `ConfigMap/loki-alerting-rules` (keys
  already ending in `.yaml` or `.yml` keep their extension).
- Wrap annotations or expressions containing Go template syntax (`{{ ... }}`) in
  `!unsafe` or `{% raw %}...{% endraw %}` so Ansible does not evaluate them; the
  role escapes them automatically for Helm's `extraObjects` template pass.
- To replace or disable the default ruleset, set `loki-alerting-rules` (or
  `loki-alerting-rules.yaml`) to a custom definition or `null`.
- Do not set `loki_helm_values.extraObjects` alongside `loki_alert_rules`, as
  `extraObjects` replaces the entire list of extra Helm manifests. If you
  previously overrode `loki_helm_values.extraObjects` to add alert rules, remove
  that override when migrating to `loki_alert_rules`.
