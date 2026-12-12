# `keycloak`

The role waits for the operator to reconcile the current Percona XtraDB Cluster
specification and for all database members to be ready and synced. This keeps
Keycloak from changing MySQL strict mode while the database pods are restarting.

## Configuration

`keycloak_helm_timeout` sets the maximum time allowed for Keycloak Helm
operations. It accepts a Go duration string such as `15m0s` and defaults to
`10m0s`.

```yaml
keycloak_helm_timeout: 15m0s
```
