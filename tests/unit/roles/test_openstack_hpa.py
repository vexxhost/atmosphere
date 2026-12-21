# Copyright (c) 2026 VEXXHOST, Inc.
# SPDX-License-Identifier: Apache-2.0

from inspect import signature
from pathlib import Path

import pytest
import yaml
from ansible.parsing.dataloader import DataLoader
from ansible.template import Templar

try:
    from ansible.template import trust_as_template
except ImportError:
    # Ansible versions before 2.19 trust template strings by default.
    def trust_as_template(value):
        return value


ROOT = Path(__file__).resolve().parents[3]


def load_vars(loader, path):
    options = {}
    if "trusted_as_template" in signature(loader.load_from_file).parameters:
        options["trusted_as_template"] = True
    return loader.load_from_file(str(path), **options)


def parse_cpu_millicores(value):
    s = str(value)
    if s.endswith("m"):
        return int(s[:-1])
    return int(float(s) * 1000)


def render_defaults(overrides=None):
    loader = DataLoader()
    defaults = load_vars(loader, ROOT / "roles/defaults/defaults/main.yml")
    return Templar(loader=loader, variables={**defaults, **(overrides or {})})


@pytest.mark.parametrize(
    "controllers, expected_min, expected_quorum",
    [
        (["aio"], 1, 1),
        (["ctl1", "ctl2"], 2, 3),
        (["ctl1", "ctl2", "ctl3"], 2, 3),
    ],
)
def test_dynamic_replica_defaults(controllers, expected_min, expected_quorum):
    templar = render_defaults({"groups": {"controllers": controllers}})
    min_rep = int(
        templar.template(trust_as_template("{{ atmosphere_openstack_min_replicas }}"))
    )
    quorum_rep = int(
        templar.template(
            trust_as_template("{{ atmosphere_openstack_quorum_replicas }}")
        )
    )
    assert min_rep == expected_min
    assert quorum_rep == expected_quorum


@pytest.mark.parametrize(
    "target_kind, target_name, min_rep, max_rep, cpu_util",
    [
        ("Deployment", "keystone-api", 1, 10, 70),
        ("Deployment", "nova-api-osapi", 2, 10, 70),
        ("StatefulSet", "magnum-conductor", 2, 6, 75),
    ],
)
def test_hpa_template_renders_valid_v2_manifest(
    target_kind, target_name, min_rep, max_rep, cpu_util
):
    loader = DataLoader()
    global_defaults = load_vars(loader, ROOT / "roles/defaults/defaults/main.yml")
    hpa_defaults = load_vars(
        loader, ROOT / "roles/openstack_helm_hpa/defaults/main.yml"
    )
    variables = {
        **global_defaults,
        **hpa_defaults,
        "groups": {"controllers": ["ctl1", "ctl2", "ctl3"]},
        "openstack_helm_hpa_target_kind": target_kind,
        "openstack_helm_hpa_target_name": target_name,
        "openstack_helm_hpa_min_replicas": min_rep,
        "openstack_helm_hpa_max_replicas": max_rep,
        "openstack_helm_hpa_cpu_utilization": cpu_util,
    }
    templar = Templar(loader=loader, variables=variables)
    rendered = templar.template(
        trust_as_template(
            (ROOT / "roles/openstack_helm_hpa/templates/hpa.yml.j2").read_text()
        )
    )
    manifest = yaml.safe_load(rendered)

    assert manifest["apiVersion"] == "autoscaling/v2"
    assert manifest["kind"] == "HorizontalPodAutoscaler"
    assert manifest["metadata"]["name"] == target_name
    assert manifest["metadata"]["namespace"] == "openstack"
    assert manifest["spec"]["scaleTargetRef"] == {
        "apiVersion": "apps/v1",
        "kind": target_kind,
        "name": target_name,
    }
    assert isinstance(manifest["spec"]["minReplicas"], int)
    assert isinstance(manifest["spec"]["maxReplicas"], int)
    assert manifest["spec"]["minReplicas"] == min_rep
    assert manifest["spec"]["maxReplicas"] == max_rep
    assert manifest["spec"]["metrics"][0]["resource"]["name"] == "cpu"
    assert isinstance(
        manifest["spec"]["metrics"][0]["resource"]["target"]["averageUtilization"], int
    )
    assert (
        manifest["spec"]["metrics"][0]["resource"]["target"]["averageUtilization"]
        == cpu_util
    )
    assert manifest["spec"]["behavior"]["scaleUp"]["stabilizationWindowSeconds"] == 60
    assert (
        manifest["spec"]["behavior"]["scaleDown"]["stabilizationWindowSeconds"] == 300
    )


def test_hpa_replica_bounds_assertion():
    loader = DataLoader()
    global_defaults = load_vars(loader, ROOT / "roles/defaults/defaults/main.yml")
    hpa_defaults = load_vars(
        loader, ROOT / "roles/openstack_helm_hpa/defaults/main.yml"
    )
    tasks = load_vars(loader, ROOT / "roles/openstack_helm_hpa/tasks/main.yml")
    assertion = tasks[0]["ansible.builtin.assert"]["that"]

    for min_r, max_r, expected in [
        (1, 10, True),
        (2, 2, True),
        (0, 5, False),
        (5, 2, False),
    ]:
        templar = Templar(
            loader=loader,
            variables={
                **global_defaults,
                **hpa_defaults,
                "openstack_helm_hpa_target_name": "test-api",
                "openstack_helm_hpa_min_replicas": min_r,
                "openstack_helm_hpa_max_replicas": max_r,
            },
        )
        ok = all(
            templar.template(trust_as_template("{{ " + cond + " }}"))
            for cond in assertion
        )
        assert ok is expected


def test_all_openstack_roles_enable_resources_and_hpa():
    hpa_roles = [
        "barbican",
        "cinder",
        "coredns",
        "designate",
        "glance",
        "heat",
        "horizon",
        "ironic",
        "keystone",
        "magnum",
        "manila",
        "neutron",
        "nova",
        "octavia",
        "placement",
        "staffeln",
    ]
    resource_only_roles = ["memcached", "ovn", "openvswitch", "libvirt"]

    for role in hpa_roles:
        tasks_path = ROOT / "roles" / role / "tasks/main.yml"
        if not tasks_path.exists():
            tasks_path = ROOT / "roles" / role / "tasks/main.yaml"
        assert (
            "openstack_helm_hpa" in tasks_path.read_text()
        ), f"Role {role} must include openstack_helm_hpa"

    for role in [r for r in hpa_roles if r != "coredns"] + resource_only_roles:
        vars_data = yaml.safe_load(
            (ROOT / "roles" / role / "vars/main.yml").read_text()
        )
        helm_values = next(
            v for k, v in vars_data.items() if k.endswith("_helm_values")
        )
        assert (
            helm_values["pod"]["resources"]["enabled"] is True
        ), f"Role {role} must set pod.resources.enabled: true"


def test_kubernetes_playbook_enables_metrics_server():
    playbooks = yaml.safe_load((ROOT / "playbooks/kubernetes.yml").read_text())
    k8s_import = next(
        p for p in playbooks if p.get("import_playbook") == "vexxhost.kubernetes.site"
    )
    assert "metrics_server_enabled" in k8s_import["vars"]
    assert "metrics_server_image" in k8s_import["vars"]


def test_downstream_pxc_and_memcached_connection_budgets():
    """Verify worst-case steady-state DB & Memcached connections stay below limits."""
    pxc_vars = yaml.safe_load(
        (ROOT / "roles/percona_xtradb_cluster/vars/main.yml").read_text()
    )
    pxc_conf = pxc_vars["_percona_xtradb_cluster_spec"]["pxc"]["configuration"]
    assert "max_connections=8192" in pxc_conf
    pxc_max_connections = 8192

    # Service -> (max_replicas, workers_per_pod, pools_per_worker, max_pool_size)
    # Nova API uses api_db + cell0 + cell1 pools (3 pools); others use 1 DB pool.
    loader = DataLoader()
    global_defaults = load_vars(loader, ROOT / "roles/defaults/defaults/main.yml")

    def resolve_max(role, var_name):
        dpath = ROOT / "roles" / role / "defaults/main.yml"
        if not dpath.exists():
            dpath = ROOT / "roles" / role / "defaults/main.yaml"
        rdef = load_vars(loader, dpath)
        templar = Templar(loader=loader, variables={**global_defaults, **rdef})
        return int(templar.template(trust_as_template("{{ " + var_name + " }}")))

    db_consumers = [
        ("keystone-api", resolve_max("keystone", "keystone_hpa_max_replicas"), 4, 1, 5),
        ("barbican-api", resolve_max("barbican", "barbican_hpa_max_replicas"), 2, 1, 5),
        ("glance-api", resolve_max("glance", "glance_hpa_max_replicas"), 4, 1, 5),
        (
            "staffeln-api",
            resolve_max("staffeln", "staffeln_api_hpa_max_replicas"),
            2,
            1,
            5,
        ),
        (
            "staffeln-conductor",
            resolve_max("staffeln", "staffeln_conductor_hpa_max_replicas"),
            2,
            1,
            5,
        ),
        ("cinder-api", resolve_max("cinder", "cinder_api_hpa_max_replicas"), 4, 1, 5),
        (
            "cinder-scheduler",
            resolve_max("cinder", "cinder_scheduler_hpa_max_replicas"),
            1,
            1,
            5,
        ),
        (
            "placement-api",
            resolve_max("placement", "placement_hpa_max_replicas"),
            4,
            1,
            5,
        ),
        ("nova-api-osapi", resolve_max("nova", "nova_osapi_hpa_max_replicas"), 4, 3, 5),
        (
            "nova-api-metadata",
            resolve_max("nova", "nova_api_metadata_hpa_max_replicas"),
            4,
            2,
            5,
        ),
        (
            "nova-conductor",
            resolve_max("nova", "nova_conductor_hpa_max_replicas"),
            4,
            3,
            5,
        ),
        (
            "nova-scheduler",
            resolve_max("nova", "nova_scheduler_hpa_max_replicas"),
            4,
            2,
            5,
        ),
        (
            "neutron-server",
            resolve_max("neutron", "neutron_server_hpa_max_replicas"),
            4,
            1,
            5,
        ),
        (
            "neutron-rpc-server",
            resolve_max("neutron", "neutron_rpc_server_hpa_max_replicas"),
            4,
            1,
            5,
        ),
        ("heat-api", resolve_max("heat", "heat_api_hpa_max_replicas"), 4, 1, 5),
        ("heat-cfn", resolve_max("heat", "heat_cfn_hpa_max_replicas"), 4, 1, 5),
        ("heat-engine", resolve_max("heat", "heat_engine_hpa_max_replicas"), 4, 1, 5),
        (
            "octavia-api",
            resolve_max("octavia", "octavia_api_hpa_max_replicas"),
            4,
            1,
            5,
        ),
        (
            "octavia-worker",
            resolve_max("octavia", "octavia_worker_hpa_max_replicas"),
            4,
            1,
            5,
        ),
        ("magnum-api", resolve_max("magnum", "magnum_api_hpa_max_replicas"), 4, 1, 5),
        (
            "magnum-conductor",
            resolve_max("magnum", "magnum_conductor_hpa_max_replicas"),
            4,
            1,
            5,
        ),
        ("manila-api", resolve_max("manila", "manila_api_hpa_max_replicas"), 4, 1, 5),
        (
            "manila-scheduler",
            resolve_max("manila", "manila_scheduler_hpa_max_replicas"),
            1,
            1,
            5,
        ),
    ]
    total_steady_db_conns = sum(r * w * p * m for _, r, w, p, m in db_consumers)
    # Must stay comfortably below PXC max_connections=8192 even if every single
    # service simultaneously scales to maxReplicas.
    assert total_steady_db_conns < pxc_max_connections * 0.60, (
        f"Total worst-case steady-state DB connections ({total_steady_db_conns}) "
        f"exceeds 60% of PXC max_connections ({pxc_max_connections})"
    )


def test_aio_cpu_request_budget():
    """Verify single-node AIO OpenStack CPU requests fit cleanly on a 16-vCPU CI node."""
    aio_components = [
        ("memcached", ["memcached", "prometheus_memcached_exporter"]),
        ("keystone", ["api"]),
        ("barbican", ["api"]),
        ("glance", ["api"]),
        ("staffeln", ["api", "conductor"]),
        ("cinder", ["api", "scheduler", "volume", "backup"]),
        ("placement", ["api"]),
        (
            "nova",
            [
                "api",
                "api_metadata",
                "conductor",
                "scheduler",
                "novncproxy",
                "compute",
                "ssh",
            ],
        ),
        (
            "neutron",
            [
                "server",
                "rpc_server",
                "periodic_worker",
                "ovn_maintenance_worker",
                "netns_cleanup_cron",
                ("agent", "ovn_metadata"),
                ("agent", "ovn_vpn"),
            ],
        ),
        ("heat", ["api", "cfn", "engine"]),
        ("octavia", ["api", "worker", "housekeeping", "health_manager"]),
        ("magnum", ["api", "conductor"]),
        ("manila", ["api", "scheduler", "share", "data"]),
        ("horizon", ["server"]),
        (
            "ovn",
            [
                "ovn_ovsdb_nb",
                "ovn_ovsdb_sb",
                "ovn_northd",
                "ovn_controller",
                "ovn_logging_parser",
                "vector",
            ],
        ),
        ("openvswitch", [("ovs", "db"), ("ovs", "vswitchd")]),
        ("libvirt", ["libvirt"]),
    ]

    total_cpu_m = 0
    for role, keys in aio_components:
        vars_data = yaml.safe_load(
            (ROOT / "roles" / role / "vars/main.yml").read_text()
        )
        helm_values = next(
            v for k, v in vars_data.items() if k.endswith("_helm_values")
        )
        res = helm_values["pod"]["resources"]
        for key in keys:
            node = res[key[0]][key[1]] if isinstance(key, tuple) else res[key]
            total_cpu_m += parse_cpu_millicores(node["requests"]["cpu"])

    # Infrastructure + Monitoring + RabbitMQ already request ~9,400m on AIO,
    # so OpenStack pods must stay <= 4,500m to preserve >= 2,000m headroom on 16-vCPU CI nodes.
    assert (
        total_cpu_m <= 4500
    ), f"Total AIO OpenStack CPU requests ({total_cpu_m}m) exceeds 4500m budget"
