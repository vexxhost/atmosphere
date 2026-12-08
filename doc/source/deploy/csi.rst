#################
CSI Configuration
#################

This section details how to configure Container Storage Interfaces (CSI) for
your Kubernetes cluster that Atmosphere runs on. You will need to follow the
steps below to enable specific CSI drivers based on your storage requirements.

.. admonition:: Storing secrets securely
    :class: tip

    When configuring CSI drivers, it is important to store sensitive
    information securely. You can use Ansible Vault to encrypt your inventory
    file and store it in a secure location. For more information on how to
    use Ansible Vault, refer to the `Ansible documentation <https://docs.ansible.com/ansible/latest/user_guide/vault.html>`_.

********
Ceph RBD
********

If you are using the Ceph storage solution that Atmosphere deploys out of the
box, no additional configuration is required. The necessary settings are
automatically applied during the installation process.

External Ceph cluster
=====================

You can configure the CSI driver to connect to an external Ceph cluster without
requiring SSH access to the Ceph monitors.

First, create a pool on your external Ceph cluster for Kubernetes storage:

.. code-block:: bash

    ceph osd pool create kube
    ceph osd pool application enable kube rbd
    ceph osd pool set kube pg_autoscale_mode on

Next, create a user with the appropriate capabilities for the CSI driver:

.. code-block:: bash

    ceph auth get-or-create client.kube \
        mon 'profile rbd' \
        mgr 'profile rbd pool=kube' \
        osd 'profile rbd pool=kube'

Retrieve the cluster ID:

.. code-block:: bash

    ceph fsid

Retrieve the monitor addresses:

.. code-block:: bash

    ceph mon dump -f json | jq -r '.mons[].addr | split(":")[0]'

Retrieve the keyring for the user:

.. code-block:: bash

    ceph auth get-key client.kube

Finally, configure your Ansible inventory with the retrieved values:

.. code-block:: yaml

    ceph_csi_rbd_ceph_fsid: "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
    ceph_csi_rbd_monitors:
      - "10.0.0.1"
      - "10.0.0.2"
      - "10.0.0.3"
    ceph_csi_rbd_keyring: "AQD...=="

Replace the placeholder values with the actual values from your Ceph cluster.
When you define these variables, Atmosphere skips the SSH-based discovery and
user creation tasks.

.. admonition:: Pool and user names
    :class: tip

    If you want to use different names for the pool or user, you can set
    ``ceph_csi_rbd_pool`` and ``ceph_csi_rbd_id`` respectively. Make sure the
    user capabilities match the pool name you configure.

***************
Dell PowerStore
***************

For environments requiring the integration of PowerStore for storage,
configure the PowerStore CSI driver by updating your Ansible inventory as
follows:

.. code-block:: yaml

    csi_driver: powerstore
    powerstore_csi_config:
      arrays:
        - endpoint: https://<FILL IN>/api/rest
          globalID: <FILL IN>
          username: <FILL IN>
          password: <FILL IN>
          skipCertificateValidation: true
          isDefault: true
          blockProtocol: <FILL IN> # FC or iSCSI

Ensure that you replace ``<FILL IN>`` with actual values relevant to your
PowerStore configuration. This includes specifying the block protocol, which
can either be Fibre Channel (FC) or iSCSI, depending on your network
infrastructure.

**************
NetApp Trident
**************

For environments using NetApp ONTAP storage such as AFF arrays, configure the
Trident CSI driver by updating your Ansible inventory as follows:

.. code-block:: yaml

    csi_driver: trident
    trident_csi_management_lif: <FILL IN>
    trident_csi_username: <FILL IN>
    trident_csi_password: <FILL IN>

For SAN backends, set ``multipathd_arrays`` separately in the host group
inventory as shown in :ref:`trident-san-multipathing`.

Use ``trident`` as the Atmosphere ``csi_driver`` value. The Kubernetes CSI
provisioner remains ``csi.trident.netapp.io``, and the backend driver is
selected separately with values such as ``ontap-san``,
``ontap-san-economy``, or ``ontap-nas``.

By default, Atmosphere configures Trident with the ``ontap-san`` storage driver
and ``trident_csi_access_protocol: iscsi``. It creates the ``general``
StorageClass using the ``csi.trident.netapp.io`` provisioner. This is
appropriate for ``ReadWriteOnce`` PVCs backed by iSCSI LUNs.

Atmosphere sets ``trident_csi_fs_type: ext4`` by default for block-backed PVCs
so Kubernetes ``fsGroup`` handling works as expected. Valid block filesystem
values are ``ext3``, ``ext4``, and ``xfs``.

For deployments that expect a large number of PVCs, consider using
``trident_csi_storage_driver: ontap-san-economy``.

To use Fibre Channel with the ``ontap-san`` driver, set
``trident_csi_access_protocol: fc``. FC should only be used for bare-metal
Kubernetes nodes with host HBA presentation and switch zoning already in place:

.. code-block:: yaml

    csi_driver: trident
    trident_csi_storage_driver: ontap-san
    trident_csi_access_protocol: fc
    trident_csi_management_lif: <FILL IN>
    trident_csi_username: <FILL IN>
    trident_csi_password: <FILL IN>

The ``ontap-san`` driver also supports NVMe/TCP by setting
``trident_csi_access_protocol: nvme``. The ``ontap-san-economy`` driver
supports iSCSI only.

If you need shared ``ReadWriteMany`` PVCs, use an ONTAP NAS backend instead:

.. code-block:: yaml

    csi_driver: trident
    trident_csi_storage_driver: ontap-nas
    trident_csi_access_protocol: nfs
    trident_csi_management_lif: <FILL IN>
    trident_csi_username: <FILL IN>
    trident_csi_password: <FILL IN>

For ``trident_csi_access_protocol: nfs``, Atmosphere defaults
``trident_csi_fs_type`` to ``nfs`` because Trident presents an NFS filesystem
for ONTAP NAS volumes. Atmosphere installs NFS client tools on each node.

Atmosphere does not set ``trident_csi_svm`` or ``trident_csi_data_lif`` by
default. Set ``trident_csi_svm`` only when using cluster-scoped credentials
and the backend must target a specific SVM. Set ``trident_csi_data_lif`` only
for NAS backends when a specific data LIF must be selected. Do not set
``trident_csi_data_lif`` for SAN backends.

The driver uses the bundled Trident 26.10.0 operator Helm chart. Its operator,
Trident, autosupport, Helm hook, and CSI sidecar images are pinned in the release
manifest and use ``atmosphere_image_prefix`` and ``atmosphere_image_mirrors``.
No installer archive is downloaded during deployment. Set
``trident_csi_namespace`` to choose the installation namespace.

Periodic NetApp autosupport reporting is silenced by default. Set
``trident_csi_silence_autosupport: false`` to enable it.

By default, Trident chooses the ONTAP API according to the backend and ONTAP
version. NVMe backends always require REST. ``trident_csi_use_rest`` accepts
``null`` for automatic selection, ``true`` for REST, or ``false`` for ZAPI;
explicit ZAPI selection is rejected for NVMe. Use REST with ASA r2 systems.

The default volume name template includes ``trident_csi_storage_prefix`` and
truncates the PVC name so ONTAP volume names stay within length limits. Mark
custom templates with ``!unsafe`` so Ansible does not try to render them:

.. code-block:: yaml

    trident_csi_name_template: !unsafe >-
      {{ .config.StoragePrefix }}{{ .volume.Name }}_{{ .volume.Namespace }}_{{ printf "%.63s" .volume.RequestName }}

The Trident backend is named after ``trident_csi_storage_driver`` by default.
Set ``trident_csi_backend_config_name`` to choose a different name.

You can pass additional backend options through
``trident_csi_backend_options`` and additional StorageClass parameters through
``trident_csi_storage_class_parameters``.

For test environments that do not have access to ONTAP yet, set
``trident_csi_wait_for_backend: false`` so the role can validate the operator,
backend object, and StorageClass without waiting for a successful backend bind.

Host preparation
================

The CSI playbook prepares the controllers before installing the operator,
backend and StorageClass. Atmosphere schedules every workload that uses
persistent volumes on the control plane, so the Trident operator, controller
plugin and node plugin run only on nodes labelled
``openstack-control-plane: enabled``. Compute nodes are not changed by Trident;
the ``multipathd`` and ``iscsi`` roles continue to manage them for Cinder.

If workloads with persistent volumes run on other nodes, change
``trident_csi_node_selector`` to include them and make sure those nodes are
prepared in the same way as controllers. Volumes cannot attach on nodes without
the Trident node plugin.

For iSCSI, it installs the required tools, sets
``node.session.scan = manual``, starts the services and ensures each node has
an initiator name. Existing names are preserved and duplicates among
controllers cause an error.

The ``node.session.scan`` setting applies host-wide. On hosts that are both
controllers and computes it also covers Cinder iSCSI attachments. The
OpenStack block storage connector scans the LUNs it attaches explicitly, so
attachments are unaffected.

For NVMe/TCP, it installs ``nvme-cli`` and any missing extra kernel modules,
loads ``nvme-tcp`` and persists it in ``/etc/modules-load.d/``. Missing or empty
``/etc/nvme/hostnqn`` files are generated; existing NQNs are preserved and
checked for duplicates. RHEL nodes require version 9 or later for NVMe/TCP.
For Fibre Channel, host HBA presentation and switch zoning must be configured
before deployment.

.. _trident-san-multipathing:

SAN multipathing
================

Set ``multipathd_arrays`` in inventory for the controllers. Include
``netapp_ontap`` and every array used by Cinder. The Cinder volume and backup
services run on the controllers and attach volumes there to copy images and
create backups, so an array missing from the controller list loses
multipathing for those attachments. Compute nodes only need the arrays used
by Cinder. For example, controllers that use ONTAP for Trident and a
deployment that uses Pure for Cinder can have these group variables:

.. code-block:: yaml

    # group_vars/controllers.yml
    multipathd_arrays: [netapp_ontap, pure_flasharray]

    # group_vars/computes.yml
    multipathd_arrays: [pure_flasharray]

A host that is both a controller and a compute receives a single list. With
the default Ansible group ordering, ``group_vars/controllers.yml`` takes
precedence over ``group_vars/computes.yml``, so the controller list must cover
every array used on those hosts.

The shared ``multipathd`` role sets ``find_multipaths no``, blocks unknown
devices and allows only the selected array vendor/product matches. This
protects local root, LVM, Ceph OSD and Nova disks without requiring their WWIDs.
An array omitted from the list is blocked. CSI and standalone OpenStack runs
use the same host inventory, so they retain the same policy.

Available profiles are ``netapp_ontap``, ``pure_flasharray``,
``pure_flasharray_nvme``, ``nimble`` and ``powerstore``. Existing Pure and
Nimble device settings are preserved; other profiles use the built-in
``multipath-tools`` hardware table. To add a custom array profile while
keeping the built-in profiles, extend ``multipathd_array_profiles`` with
POSIX extended regular expressions for ``vendor`` and ``product`` (and an
optional ``settings`` mapping):

.. code-block:: yaml

    multipathd_array_profiles: >-
      {{ _multipathd_array_profiles | combine({'example': {'devices': [{'vendor': 'EXAMPLE', 'product': 'LUN'}]}}) }}

With an empty ``multipathd_arrays`` list, the existing multipath policy
remains unchanged. SAN preparation requires ``netapp_ontap`` in the list and
``multipathd_find_multipaths: "no"`` (quote ``"yes"`` and ``"no"`` values in
YAML). ``multipathd_blacklist_wwids`` is an optional exclusion for individual
LUNs; do not list required array LUNs there, as WWID exclusions take
precedence over device exceptions.

If another system manages multipath, set
``trident_csi_configure_multipath: false`` to skip configuration changes;
the SAN inventory requirements still apply. Before enabling array filtering
on existing hosts, check ``multipath -ll`` and ``multipath -v3 -d`` for local
disks and each enabled array, and validate volume attachment on computes.
When ``multipathd_arrays`` is set, the ``multipathd`` role also fails before
changing the configuration if an active multipath map belongs to an array that
is not listed. If ``multipath -ll`` fails, the role proceeds only when
``dmsetup ls --target multipath`` confirms that the host has no active
multipath maps. Maps whose WWID is in ``multipathd_blacklist_wwids`` are
ignored; set ``multipathd_check_active_maps: false`` only after detaching
unlisted volumes. This check only covers volumes attached during the run, so
it does not replace listing every array the host uses.

*********
IBM Block
*********

If you're using a storage array that is compatible with the IBM Block CSI
driver, you can configure it by updating your Ansible inventory as follows:

.. code-block:: yaml

    csi_driver: ibm_block
    ibm_block_csi_driver_management_address: <FILL IN>
    ibm_block_csi_driver_username: <FILL IN>
    ibm_block_csi_driver_password: <FILL IN>
    ibm_block_csi_driver_pool: <FILL IN>
    ibm_block_csi_driver_io_group: <FILL IN>

Optionally, you can control the ``SpaceEfficiency`` setting which defaults to
`thin` to enable thin provisioning.  To change it to any other value, you
can set the following variable:

.. code-block:: yaml

    ibm_block_csi_driver_space_efficiency: <FILL IN>

Ensure that you replace ``<FILL IN>`` with actual values relevant to your IBM
Block configuration.  You can use the `Creating a StorageClass <https://www.ibm.com/docs/en/stg-block-csi-driver/1.11.3?topic=configuring-creating-storageclass>`_
documentation to help you determine the values to use.

********
Portworx
********

If you are using a Pure Storage array for your block storage, you can use the
Portworx CSI driver to integrate it with your Kubernetes cluster.  Portworx
automatically enables a custom license when integrated with Pure Storage
arrays (FA/FB edition).

To configure the Portworx CSI driver, update your Ansible inventory as follows:

.. code-block:: yaml

    csi_driver: portworx
    portworx_pure_flasharray_san_type: <FILL IN> # FC or ISCSI
    portworx_pure_json:
      FlashBlades: []
      FlashArrays:
        - MgmtEndPoint: <FILL IN>
          APIToken: <FILL IN>

For more information about how the ``portworx_pure_json`` variable is used,
you can refer to the `Pure Storage FlashArray and FlashBlade JSON file reference <https://docs.portworx.com/portworx-enterprise/reference/pure-reference/pure-json-reference>`_.

********
StorPool
********

For environments requiring the integration of StorPool for storage, configure
the StorPool CSI driver by updating your Ansible inventory as follows:

.. code-block:: yaml

    csi_driver: storpool
    storpool_csi_template: k8s

The ``storpool_csi_template`` variable specifies the StorPool template to use
for the deployment which is set to ``k8s`` in the example above.

*******************
HPE Nimble storage
*******************

For environments using HPE Nimble storage (including HPE Alletra 5000/6000),
configure the HPE Nimble CSI driver by updating your Ansible inventory as
follows:

.. code-block:: yaml

    csi_driver: hpe-nimble
    hpe_nimble_csi_backend: <FILL IN>
    hpe_nimble_csi_username: <FILL IN>
    hpe_nimble_csi_password: <FILL IN>
    hpe_nimble_csi_access_protocol: iscsi  # iscsi or fc

Make sure that you replace ``<FILL IN>`` with actual values relevant to your HPE
Nimble configuration. The backend address should be the management IP or
host name of your Nimble storage array. The
``hpe_nimble_csi_access_protocol`` variable defaults to ``iscsi``.

.. admonition:: Prerequisites
    :class: important

    The HPE Nimble CSI driver requires:

    - Nimble OS 5.x or later on the storage array
    - A user account on the Nimble array with at least ``poweruser`` role
    - For iSCSI mode (``hpe_nimble_csi_access_protocol: iscsi``):

      - iSCSI initiator software installed on compute nodes (automatically
        handled by the ``iscsi`` role)
      - Network connectivity between compute nodes and the Nimble array on a
        flat network (the driver doesn't support iSCSI traffic routing)
    - For Fibre Channel mode (``hpe_nimble_csi_access_protocol: fc``):

      - ``multipathd`` and ``sg3_utils`` installed on compute nodes
      - Fibre Channel zoning and World Wide Port Name (WWPN) initiator groups
        configured on the array
      - ``open-iscsi`` is not required

For more information about the HPE CSI Driver, refer to the `HPE Storage
Container Orchestrator Documentation <https://scod.hpedev.io/csi_driver/index.html>`_.
