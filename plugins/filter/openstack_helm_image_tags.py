# Copyright (c) 2023 VEXXHOST, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
# WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
# License for the specific language governing permissions and limitations
# under the License.

from __future__ import absolute_import, division, print_function

__metaclass__ = type

from ansible.errors import AnsibleFilterError

DOCUMENTATION = """
  name: openstack_helm_image_tags
  short_description: Generate list of image tags for an OpenStack Helm chart
  version_added: 0.13.0
  description:
    - Use an image manifest list to generate image tags for OpensStack Helm
  options:
    _input:
      type: dict
      required: true
      description:
          - Image manifest list
    chart:
      type: string
      required: true
      description:
        - OpenStack Helm chart name to generate image tags for
  author:
    - Mohammed Naser <mnaser@vexxhost.com>
"""

EXAMPLES = """
  - name: Generate image tags for Magnum OpenStack Helm chart
    ansible.builtin.debug:
      msg: "{{ atmosphere_images | community.general.openstack_helm_image_tags('magnum') }}"
"""

RETURN = """
  _value:
    description: Dictionary of image tags for the OpenStack Helm chart
    type: dict
"""

CHART_IMAGE_TAGS = {
    "barbican": [
        "bootstrap",
        "dep_check",
        "db_init",
        "barbican_db_sync",
        "db_drop",
        "ks_user",
        "ks_service",
        "ks_endpoints",
        "barbican_api",
        "rabbit_init",
    ],
    "cinder": [
        "db_init",
        "cinder_db_sync",
        "db_drop",
        "rabbit_init",
        "ks_user",
        "ks_service",
        "ks_endpoints",
        "cinder_api",
        "bootstrap",
        "cinder_scheduler",
        "cinder_volume",
        "cinder_volume_usage_audit",
        "cinder_storage_init",
        "cinder_backup",
        "cinder_backup_storage_init",
        "dep_check",
    ],
    "designate": [
        "bootstrap",
        "db_init",
        "db_drop",
        "rabbit_init",
        "ks_user",
        "ks_service",
        "ks_endpoints",
        "dep_check",
        "designate_db_sync",
        "designate_api",
        "designate_central",
        "designate_mdns",
        "designate_worker",
        "designate_producer",
        "designate_sink",
    ],
    "glance": [
        "glance_storage_init",
        "glance_metadefs_load",
        "db_init",
        "glance_db_sync",
        "db_drop",
        "ks_user",
        "ks_service",
        "ks_endpoints",
        "rabbit_init",
        "glance_api",
        "bootstrap",
        "dep_check",
    ],
    "heat": [
        "bootstrap",
        "db_init",
        "heat_db_sync",
        "db_drop",
        "rabbit_init",
        "ks_user",
        "ks_service",
        "ks_endpoints",
        "heat_api",
        "heat_cfn",
        "heat_cloudwatch",
        "heat_engine",
        "heat_engine_cleaner",
        "heat_purge_deleted",
        "dep_check",
    ],
    "horizon": [
        "db_init",
        "horizon_db_sync",
        "db_drop",
        "horizon",
        "dep_check",
    ],
    "ironic": [
        "ironic_manage_cleaning_network",
        "ironic_retrive_cleaning_network",
        "ironic_retrive_swift_config",
        "bootstrap",
        "db_drop",
        "db_init",
        "ironic_db_sync",
        "ks_user",
        "ks_service",
        "ks_endpoints",
        "rabbit_init",
        "ironic_api",
        "ironic_conductor",
        "ironic_pxe",
        "ironic_pxe_init",
        "ironic_pxe_http",
        "dep_check",
    ],
    "keystone": [
        "bootstrap",
        "db_init",
        "keystone_db_sync",
        "db_drop",
        "ks_user",
        "rabbit_init",
        "keystone_fernet_setup",
        "keystone_fernet_rotate",
        "keystone_credential_setup",
        "keystone_credential_rotate",
        "keystone_credential_cleanup",
        "keystone_api",
        "keystone_domain_manage",
        "dep_check",
    ],
    "libvirt": [
        "libvirt",
        "libvirt_tls_sidecar",
        "libvirt_exporter",
        "ceph_config_helper",
        "dep_check",
        "kubectl",
    ],
    "magnum": [
        "bootstrap",
        "db_init",
        "magnum_db_sync",
        "db_drop",
        "rabbit_init",
        "ks_user",
        "ks_service",
        "ks_endpoints",
        "magnum_api",
        "magnum_conductor",
        "dep_check",
    ],
    "manila": [
        "bootstrap",
        "dep_check",
        "db_init",
        "manila_db_sync",
        "db_drop",
        "ks_user",
        "ks_service",
        "ks_endpoints",
        "manila_api",
        "manila_data",
        "manila_scheduler",
        "manila_share",
        "rabbit_init",
    ],
    "memcached": [
        "dep_check",
        "memcached",
        "prometheus_memcached_exporter",
    ],
    "neutron": [
        "bootstrap",
        "db_init",
        "neutron_db_sync",
        "db_drop",
        "rabbit_init",
        "ks_user",
        "ks_service",
        "ks_endpoints",
        "netoffload",
        "neutron_server",
        "neutron_rpc_server",
        "neutron_dhcp",
        "neutron_metadata",
        "neutron_ovn_metadata",
        "neutron_l3",
        "neutron_l2gw",
        "neutron_openvswitch_agent",
        "neutron_linuxbridge_agent",
        "neutron_sriov_agent",
        "neutron_sriov_agent_init",
        "neutron_bagpipe_bgp",
        "neutron_bgp_dragent",
        "neutron_ironic_agent_init",
        "neutron_ironic_agent",
        "neutron_netns_cleanup_cron",
        "dep_check",
    ],
    "nova": [
        "bootstrap",
        "db_drop",
        "db_init",
        "dep_check",
        "rabbit_init",
        "ks_user",
        "ks_service",
        "nova_archive_deleted_rows",
        "ks_endpoints",
        "nova_api",
        "nova_cell_setup",
        "nova_cell_setup_init",
        "nova_compute",
        "nova_compute_ironic",
        "nova_compute_ssh",
        "nova_conductor",
        "nova_db_sync",
        "nova_novncproxy",
        "nova_novncproxy_assets",
        "nova_scheduler",
        "nova_storage_init",
        "nova_service_cleaner",
        "nova_spiceproxy",
        "nova_spiceproxy_assets",
    ],
    "octavia": [
        "bootstrap",
        "db_init",
        "octavia_db_sync",
        "db_drop",
        "rabbit_init",
        "ks_user",
        "ks_service",
        "ks_endpoints",
        "dep_check",
        "octavia_api",
        "octavia_worker",
        "octavia_housekeeping",
        "octavia_health_manager",
        "octavia_health_manager_init",
        "openvswitch_vswitchd",
    ],
    "openvswitch": [
        "openvswitch_db_server",
        "openvswitch_vswitchd",
        "dep_check",
    ],
    "ovn": [
        "ovn_ovsdb_nb",
        "ovn_ovsdb_sb",
        "ovn_northd",
        "ovn_controller",
        "ovn_controller_kubectl",
        "dep_check",
        "vector",
        "ovn_logging_parser",
    ],
    "placement": [
        "placement",
        "ks_user",
        "ks_service",
        "ks_endpoints",
        "db_init",
        "db_drop",
        "placement_db_sync",
        "dep_check",
    ],
    "senlin": [
        "bootstrap",
        "db_init",
        "senlin_db_sync",
        "db_drop",
        "rabbit_init",
        "ks_user",
        "ks_service",
        "ks_endpoints",
        "senlin_api",
        "senlin_conductor",
        "senlin_engine",
        "senlin_engine_cleaner",
        "senlin_health_manager",
        "dep_check",
    ],
    "staffeln": [
        "bootstrap",
        "dep_check",
        "db_init",
        "db_drop",
        "staffeln_db_sync",
        "staffeln_api",
        "staffeln_conductor",
    ],
    "tempest": [
        "dep_check",
        "tempest_run_tests",
        "ks_user",
    ],
}


def openstack_helm_image_tags(value, chart):
    """Generate image tags for OpenStack Helm charts."""
    if not isinstance(value, dict):
        raise AnsibleFilterError("openstack_helm_image_tags expects a dictionary")

    if chart not in CHART_IMAGE_TAGS:
        raise AnsibleFilterError(
            "openstack_helm_image_tags does not know chart %r" % (chart,)
        )

    return {image: value[image] for image in CHART_IMAGE_TAGS[chart]}


class FilterModule(object):
    def filters(self):
        return {"openstack_helm_image_tags": openstack_helm_image_tags}
