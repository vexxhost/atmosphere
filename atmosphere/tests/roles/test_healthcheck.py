# Copyright (c) 2026 VEXXHOST, Inc.
# SPDX-License-Identifier: Apache-2.0

import requests
from kubernetes import client, config
from oslotest import base


class TestAPIHealthcheck(base.BaseTestCase):
    def test_api_readiness(self):
        # AIO does not deploy Designate. Heat and Nova each have two APIs.
        expected = {
            "barbican-api",
            "cinder-api",
            "glance-api",
            "heat-api",
            "heat-cfn",
            "keystone-api",
            "magnum-api",
            "manila-api",
            "neutron-server",
            "nova-api-metadata",
            "nova-api-osapi",
            "octavia-api",
        }
        config.load_kube_config()
        pods = client.CoreV1Api().list_namespaced_pod(
            "openstack", field_selector="status.phase=Running"
        )
        checked = set()
        with requests.Session() as session:
            session.trust_env = False
            for pod in pods.items:
                api = pod.spec.service_account_name
                if api not in expected or pod.metadata.deletion_timestamp:
                    continue
                for container in pod.spec.containers:
                    probe = container.readiness_probe
                    if not probe or not probe.http_get:
                        continue
                    target = probe.http_get
                    self.assertEqual("/healthcheck", target.path, api)
                    url = (
                        f"{target.scheme.lower()}://{pod.status.pod_ip}"
                        f":{target.port}{target.path}"
                    )
                    response = session.get(url, allow_redirects=False, timeout=5)
                    self.assertEqual(200, response.status_code, api)
                    checked.add(api)
        self.assertEqual(expected, checked)
