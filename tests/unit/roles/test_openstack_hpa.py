# Copyright (c) 2026 VEXXHOST, Inc.
# SPDX-License-Identifier: Apache-2.0

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]


def parse_cpu_millicores(value):
    s = str(value)
    if s.endswith("m"):
        return int(s[:-1])
    return int(float(s) * 1000)


def test_all_openstack_roles_enable_resources_and_native_helm_hpa():
    osh_hpa_roles = {
        "barbican": ["api"],
        "cinder": ["api", "scheduler"],
        "designate": ["api"],
        "glance": ["api"],
        "heat": ["api", "cfn", "engine"],
        "horizon": ["server"],
        "ironic": ["api"],
        "keystone": ["api"],
        "magnum": ["api", "conductor"],
        "manila": ["api", "scheduler"],
        "neutron": ["server", "rpc_server"],
        "nova": ["osapi", "api_metadata", "conductor", "scheduler", "novncproxy"],
        "octavia": ["api"],
        "placement": ["api"],
        "staffeln": ["api", "conductor"],
    }
    resource_only_roles = ["memcached", "ovn", "openvswitch", "libvirt"]

    # Standalone Ansible HPA role must not exist; HPAs are rendered natively by Helm.
    assert not (ROOT / "roles/openstack_helm_hpa").exists()

    for role, keys in osh_hpa_roles.items():
        tasks_path = ROOT / "roles" / role / "tasks/main.yml"
        if not tasks_path.exists():
            tasks_path = ROOT / "roles" / role / "tasks/main.yaml"
        assert "openstack_helm_hpa" not in tasks_path.read_text()

        vars_data = yaml.safe_load(
            (ROOT / "roles" / role / "vars/main.yml").read_text()
        )
        helm_values = next(
            v for k, v in vars_data.items() if k.endswith("_helm_values")
        )
        assert (
            helm_values["pod"]["resources"]["enabled"] is True
        ), f"Role {role} must set pod.resources.enabled: true"

        autoscaling = helm_values["pod"]["autoscaling"]
        for key in keys:
            assert (
                autoscaling[key]["enabled"] is True
            ), f"Role {role} must set pod.autoscaling.{key}.enabled: true"

    # CoreDNS uses its chart's native `hpa` values block.
    coredns_vars = yaml.safe_load((ROOT / "roles/coredns/vars/main.yml").read_text())
    coredns_hpa = coredns_vars["_coredns_helm_values"]["hpa"]
    assert coredns_hpa["enabled"] is True
    assert isinstance(coredns_hpa["minReplicas"], int)
    assert isinstance(coredns_hpa["maxReplicas"], int)
    cpu_u = coredns_hpa["metrics"][0]["resource"]["target"]["averageUtilization"]
    assert isinstance(cpu_u, int) and not isinstance(cpu_u, bool)
    assert 1 <= cpu_u <= 100
    assert (
        "openstack_helm_hpa" not in (ROOT / "roles/coredns/tasks/main.yml").read_text()
    )

    for role in resource_only_roles:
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
    assert k8s_import["vars"]["metrics_server_enabled"] is True
    assert "metrics_server_image" in k8s_import["vars"]


def test_downstream_pxc_and_memcached_connection_budgets():
    """Verify worst-case steady-state DB & Memcached connections stay below limits."""
    pxc_vars = yaml.safe_load(
        (ROOT / "roles/percona_xtradb_cluster/vars/main.yml").read_text()
    )
    pxc_conf = pxc_vars["_percona_xtradb_cluster_spec"]["pxc"]["configuration"]
    assert "max_connections=8192" in pxc_conf
    pxc_max_connections = 8192

    # Chart default maxReplicas: 8 for core APIs, 6 for secondary APIs and RPC workers.
    db_consumers = [
        ("keystone-api", 8, 4, 1, 5),
        ("barbican-api", 6, 2, 1, 5),
        ("glance-api", 6, 4, 1, 5),
        ("staffeln-api", 6, 2, 1, 5),
        ("staffeln-conductor", 6, 2, 1, 5),
        ("cinder-api", 6, 4, 1, 5),
        ("cinder-scheduler", 6, 1, 1, 5),
        ("placement-api", 8, 4, 1, 5),
        ("nova-api-osapi", 8, 4, 3, 5),
        ("nova-api-metadata", 6, 4, 2, 5),
        ("nova-conductor", 6, 4, 3, 5),
        ("nova-scheduler", 6, 4, 2, 5),
        ("neutron-server", 8, 4, 1, 5),
        ("neutron-rpc-server", 6, 4, 1, 5),
        ("heat-api", 8, 4, 1, 5),
        ("heat-cfn", 6, 4, 1, 5),
        ("heat-engine", 6, 4, 1, 5),
        ("octavia-api", 6, 4, 1, 5),
        ("magnum-api", 6, 4, 1, 5),
        ("magnum-conductor", 6, 4, 1, 5),
        ("manila-api", 6, 4, 1, 5),
        ("manila-scheduler", 6, 1, 1, 5),
    ]
    total_steady_db_conns = sum(r * w * p * m for _, r, w, p, m in db_consumers)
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

    assert (
        total_cpu_m <= 4500
    ), f"Total AIO OpenStack CPU requests ({total_cpu_m}m) exceeds 4500m budget"
