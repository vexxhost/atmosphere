# `cinder`

## Active-Active volume services

Atmosphere runs Cinder volume and backup workers as StatefulSets so every
replica keeps a stable, unique Cinder host identity across restarts. Tooz locks
are coordinated through the TLS-enabled Valkey Sentinel service deployed by
Atmosphere.

The defaults target Atmosphere's `valkey.openstack.svc.cluster.local:26379`
Sentinel service and `valkey-server-certs` TLS secret. Deployments that rename
or externalize Valkey can override `cinder_coordination_host`,
`cinder_coordination_port`, and `cinder_coordination_secret_name`, or provide a
complete `cinder_coordination_backend_url`.

The default RBD volume driver supports Cinder Active-Active operation. A custom
driver must declare `SUPPORTS_ACTIVE_ACTIVE` before it can join the volume
cluster. For a driver that does not support Active-Active, use one volume
replica and disable the Cinder cluster:

```yaml
cinder_volume_replicas: 1
cinder_volume_cluster_name: null
```

## Policy defaults

When Staffeln is enabled, project members can delete their project's backups
that Staffeln does not manage. Administrators retain their existing access.
Custom rules set through `cinder_helm_values.conf.policy` still apply.

## Operations

### Auditing orphan attachments

It's possible that over time, there are some volumes that have attachments which
are no longer valid.  This can happen when a server is being deleted via Nova
but the request to delete the volume and the attachment fails.  You can get
a list of volumes which have attachments that are no longer valid by running
the following command:

```bash
for volume in $(openstack volume list --all-projects --status in-use -c ID -f value | tac); do
  for server in $(openstack volume show $volume -f json| jq -r '.attachments[0].server_id'); do
    name=$(openstack server show $server -c name -f value 2>&1)

    if [ "$name" = "No server with a name or ID of '$server' exists." ]; then
      echo openstack volume set --detached $volume
      echo openstack volume delete $volume
    else
      echo "Volume $volume is attached to $name"
    fi
  done
done
```

> **Note**
>
> You can optionally replace `--all-projects` by `--project <project_id>` in the
> `openstack volume list` command to filter the volumes by project.

## Configuring backup storage

Cinder supports a wide variety of storage backends to store volume backups. They
can be referenced from the [Cinder documentation](https://docs.openstack.org/cinder/latest/configuration/block-storage/backup-drivers.html).

### Ceph

It is possible to backup volumes into a Ceph cluster.  You are able to store
the backups inside the same Ceph cluster that is deployed by Atmosphere or an
external cluster that you deploy.

#### Atmosphere

If you're looking to use the Ceph cluster that is deployed by Atmosphere, you
will need to simply set the following inventory variables:

```yaml
cinder_helm_values:
  conf:
    cinder:
      DEFAULT:
        backup_driver: cinder.backup.drivers.ceph.CephBackupDriver
```

> **Warning**
>
> It's not recommended to use same backend for volumes and backups. If you are
> using Atmosphere's Ceph for volumes, you should use a different Ceph cluster
> for backups.

#### External

If you want to use an external Ceph cluster, you will need to set the following
inventory variables:

```yaml
cinder_helm_values:
  conf:
    cinder:
      DEFAULT:
        backup_driver: cinder.backup.drivers.ceph.CephBackupDriver
        backup_ceph_user: cinder
        backup_ceph_pool: backups
  backup:
    external_ceph_rbd:
      enabled: true
      admin_keyring: AQCBYNhjMtiXEBAA3weDsYA2zoPqOXTRijQtzg==
      conf:
        global:
          fsid: 795115d3-2b3d-567f-b5f8-72703d896b56
          mon host: 10.96.240.153,10.96.240.126,10.96.240.240
```

Atmosphere will automatically create a `cephx` user which matches the provided
`backup_ceph_user` variable.  It will also create a pool with the name of the
`backup_ceph_pool` variable.
