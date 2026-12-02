# `manila`

## Configuration

`manila_helm_timeout` sets the maximum time allowed for Manila Helm operations.
It accepts a Go duration string such as `10m0s` and defaults to `5m0s`.

```yaml
manila_helm_timeout: 10m0s
```

The Manila service image defaults to `qcow2`. If
`glance_helm_values.conf.glance.image_format.disk_formats` excludes `qcow2`,
it defaults to `raw` instead. Make sure Glance allows the selected format.
An explicit `manila_image_disk_format` takes precedence. The image upload role
converts the source image when it differs from the selected format.
