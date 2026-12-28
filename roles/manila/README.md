# `manila`

## Configuration

`manila_helm_timeout` sets the maximum time allowed for Manila Helm operations.
It accepts a Go duration string such as `10m0s` and defaults to `5m0s`.

```yaml
manila_helm_timeout: 10m0s
```

When Cinder is the default Glance store, the Manila service image defaults to
`raw` if Glance allows it. Other stores prefer `qcow2` and fall back to `raw`
if Glance excludes `qcow2`. The upload role converts the source image when
necessary. Setting `manila_image_disk_format` explicitly bypasses automatic
selection. Changing the format alone does not replace an existing image.

If Glance allows no compatible default, Manila stops before uploading the
image. Allow a compatible default format or set `manila_image_url` and
`manila_image_disk_format` explicitly to a compatible image and format.
