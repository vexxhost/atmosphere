# Copyright (c) 2026 VEXXHOST, Inc.
# SPDX-License-Identifier: Apache-2.0

import json
import os
import re
import subprocess

from kubernetes import client, config  # type: ignore
from kubernetes.stream import stream  # type: ignore
from oslotest import base  # type: ignore

config.load_kube_config()

PQC_GROUP = "X25519MLKEM768"
CLASSICAL_GROUP = "X25519"
STRICT = os.environ.get("ATMOSPHERE_PQC_STRICT", "0") == "1"


def _exec_in_pod(corev1, namespace, pod_name, command, container=None):
    kwargs = {
        "command": command,
        "stdin": False,
        "stderr": True,
        "stdout": True,
        "tty": False,
    }
    if container:
        kwargs["container"] = container
    return stream(
        corev1.connect_get_namespaced_pod_exec,
        pod_name,
        namespace,
        **kwargs,
    )


class TestPQC(base.BaseTestCase):
    """Verify post-quantum cryptography readiness across Atmosphere."""

    def setUp(self):
        super(TestPQC, self).setUp()
        self.corev1 = client.CoreV1Api()
        self.appsv1 = client.AppsV1Api()
        self.custom = client.CustomObjectsApi()

    def _find_openssl35_pod(self):
        """Locate a running pod in openstack with OpenSSL 3.5+ CLI."""
        pods = self.corev1.list_namespaced_pod(
            namespace="openstack",
            label_selector="application=keystone,component=api",
        ).items
        for pod in pods:
            if pod.status.phase == "Running":
                version = _exec_in_pod(
                    self.corev1,
                    "openstack",
                    pod.metadata.name,
                    ["openssl", "version"],
                )
                if re.search(r"OpenSSL 3\.[5-9]|OpenSSL [4-9]\.", version):
                    return ("openstack", pod.metadata.name)
        return None

    def _s_client_brief(
        self,
        target,
        servername=None,
        groups=None,
        extra_args=None,
    ):
        pod_info = self._find_openssl35_pod()
        if not pod_info:
            self.skipTest("No running pod with OpenSSL 3.5+ found.")
        namespace, pod_name = pod_info

        cmd = ["openssl", "s_client", "-connect", target, "-brief"]
        if servername:
            cmd.extend(["-servername", servername])
        if groups:
            cmd.extend(["-groups", groups])
        if extra_args:
            cmd.extend(extra_args)

        shell_cmd = " ".join(cmd) + " </dev/null 2>&1 || true"
        return _exec_in_pod(
            self.corev1,
            namespace,
            pod_name,
            ["sh", "-c", shell_cmd],
        )

    def _assert_pqc_and_fallback(
        self,
        label,
        target,
        servername=None,
        extra_args=None,
        require_pqc=False,
    ):
        pqc_out = self._s_client_brief(
            target,
            servername=servername,
            extra_args=extra_args,
        )
        if "Protocol version: TLSv1.3" not in pqc_out:
            if STRICT or require_pqc:
                self.fail(f"{label} ({target}) did not negotiate TLSv1.3:\n{pqc_out}")
            self.skipTest(f"{label} ({target}) does not expose TLSv1.3 yet.")

        if f"Negotiated TLS1.3 group: {PQC_GROUP}" not in pqc_out:
            if STRICT or require_pqc:
                self.fail(
                    f"{label} ({target}) did not negotiate {PQC_GROUP}:\n{pqc_out}"
                )
            self.skipTest(f"{label} ({target}) does not negotiate {PQC_GROUP} yet.")

        classical_out = self._s_client_brief(
            target,
            servername=servername,
            groups=CLASSICAL_GROUP,
            extra_args=extra_args,
        )
        self.assertIn(
            "Protocol version: TLSv1.3",
            classical_out,
            f"{label} ({target}) failed TLSv1.3 classical {CLASSICAL_GROUP} fallback:\n"
            f"{classical_out}",
        )
        classical_ok = (
            f"Peer Temp Key: {CLASSICAL_GROUP}" in classical_out
            or f"Negotiated TLS1.3 group: {CLASSICAL_GROUP}" in classical_out
        )
        self.assertTrue(
            classical_ok,
            f"{label} ({target}) failed classical {CLASSICAL_GROUP} fallback:\n"
            f"{classical_out}",
        )

    def test_kubernetes_apiserver_pqc_tls(self):
        svc = self.corev1.read_namespaced_service(
            name="kubernetes", namespace="default"
        )
        target = f"{svc.spec.cluster_ip}:443"
        self._assert_pqc_and_fallback("kube-apiserver", target)

    def test_etcd_pqc_tls(self):
        pods = self.corev1.list_namespaced_pod(
            namespace="kube-system",
            label_selector="component=etcd",
        ).items
        if not pods:
            self.skipTest("No etcd pods found in kube-system.")
        target = f"{pods[0].status.pod_ip}:2379"
        self._assert_pqc_and_fallback("etcd", target)

    def test_public_ingress_pqc_tls(self):
        svcs = self.corev1.list_namespaced_service(
            namespace="envoy-gateway-system",
            label_selector="gateway.envoyproxy.io/owning-gateway-name",
        ).items
        if not svcs:
            if STRICT:
                self.fail("No Envoy Gateway service found in envoy-gateway-system.")
            self.skipTest("Envoy Gateway is not deployed.")

        target = f"{svcs[0].spec.cluster_ip}:443"
        gateways = self.custom.list_namespaced_custom_object(
            group="gateway.networking.k8s.io",
            version="v1",
            namespace="envoy-gateway-system",
            plural="gateways",
        ).get("items", [])
        hostname = None
        for gw in gateways:
            for listener in gw.get("spec", {}).get("listeners", []):
                if listener.get("protocol") == "HTTPS" and listener.get("hostname"):
                    hostname = listener["hostname"].lstrip("*.")
                    break
            if hostname:
                break

        self._assert_pqc_and_fallback(
            "public-ingress",
            target,
            servername=hostname,
            require_pqc=True,
        )

    def test_valkey_pqc_tls(self):
        svcs = self.corev1.list_namespaced_service(
            namespace="openstack",
            label_selector="app.kubernetes.io/name=valkey",
        ).items
        if not svcs:
            self.skipTest("Valkey is not deployed.")
        svc = next(
            (s for s in svcs if s.spec.cluster_ip and s.spec.cluster_ip != "None"),
            None,
        )
        if not svc:
            self.skipTest("No Valkey ClusterIP service found.")
        self._assert_pqc_and_fallback("valkey", f"{svc.spec.cluster_ip}:6379")

    def test_rabbitmq_pqc_tls(self):
        svcs = self.corev1.list_namespaced_service(
            namespace="openstack",
            label_selector="app.kubernetes.io/part-of=rabbitmq",
        ).items
        amqps_target = None
        for svc in svcs:
            if not svc.spec.cluster_ip or svc.spec.cluster_ip == "None":
                continue
            ports = {p.port for p in (svc.spec.ports or [])}
            if 5671 in ports:
                amqps_target = f"{svc.spec.cluster_ip}:5671"
                break
        if not amqps_target:
            if STRICT:
                self.fail("No RabbitMQ AMQPS (5671) service found.")
            self.skipTest("RabbitMQ TLS (5671) is not enabled.")
        self._assert_pqc_and_fallback("rabbitmq", amqps_target)

    def test_ovn_ovsdb_pqc_tls(self):
        if os.environ.get("ATMOSPHERE_NETWORK_BACKEND") != "ovn":
            self.skipTest("OVN is not deployed on this cloud.")
        for svc_name, port in [
            ("ovn-ovsdb-nb", 6641),
            ("ovn-ovsdb-sb", 6642),
        ]:
            svc = self.corev1.read_namespaced_service(
                name=svc_name, namespace="openstack"
            )
            self._assert_pqc_and_fallback(svc_name, f"{svc.spec.cluster_ip}:{port}")

    def test_cilium_ipsec_encryption(self):
        pods = self.corev1.list_namespaced_pod(
            namespace="kube-system",
            label_selector="k8s-app=cilium",
        ).items
        if not pods:
            self.skipTest("No Cilium pods found.")
        output = _exec_in_pod(
            self.corev1,
            "kube-system",
            pods[0].metadata.name,
            ["sh", "-c", "cilium-dbg encrypt status || cilium encrypt status"],
            container="cilium-agent",
        )
        if "Encryption: IPsec" not in output:
            if STRICT:
                self.fail(f"Cilium IPsec is not active:\n{output}")
            self.skipTest("Cilium IPsec encryption is not enabled.")
        self.assertIn("Encryption: IPsec", output)

    def test_ceph_msgr2_secure_mode(self):
        result = subprocess.run(
            [
                "cephadm",
                "shell",
                "--",
                "ceph",
                "config",
                "dump",
                "--format",
                "json",
            ],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            self.skipTest("cephadm is not available on this node.")
        entries = json.loads(result.stdout)
        mode = next(
            (
                item.get("value", "")
                for item in entries
                if item.get("section") == "global"
                and item.get("name") == "ms_cluster_mode"
            ),
            "",
        )
        if mode != "secure":
            if STRICT:
                self.fail(f"Expected Ceph ms_cluster_mode='secure', got '{mode}'.")
            self.skipTest(f"Ceph ms_cluster_mode is '{mode}', not 'secure'.")
        self.assertEqual("secure", mode)

    def test_nova_ssh_pqc_kex(self):
        if os.environ.get("ATMOSPHERE_PQC_SSH_STRICT", "0") != "1":
            self.skipTest("nova-ssh PQC check gated on ATMOSPHERE_PQC_SSH_STRICT=1.")
        pods = self.corev1.list_namespaced_pod(
            namespace="openstack",
            label_selector="application=nova,component=compute",
        ).items
        if not pods:
            self.skipTest("No nova-compute pods found.")
        output = _exec_in_pod(
            self.corev1,
            "openstack",
            pods[0].metadata.name,
            ["sshd", "-T"],
            container="nova-compute-ssh",
        )
        self.assertIn("mlkem768x25519-sha256", output)
