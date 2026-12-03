# Copyright (c) 2026 VEXXHOST, Inc.
# SPDX-License-Identifier: Apache-2.0

import os

import pytest
import yaml
from ansible.errors import AnsibleFilterError
from ansible.parsing.yaml.objects import AnsibleMapping, AnsibleSequence, AnsibleUnicode
from ansible.utils.unsafe_proxy import wrap_var
from ansible_collections.vexxhost.atmosphere.plugins.filter.loki import (
    FilterModule,
    loki_alert_rules_to_configmap_data,
)

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
LOKI_VARS = os.path.join(ROOT, "roles", "loki", "vars", "main.yml")


def _load_default_alert_rules():
    with open(LOKI_VARS) as f:
        return yaml.safe_load(f)["_loki_default_alert_rules"]


def test_filter_module_registers_filter():
    filters = FilterModule().filters()
    assert (
        filters["loki_alert_rules_to_configmap_data"]
        is loki_alert_rules_to_configmap_data
    )


def test_default_alert_rules_render_valid_yaml():
    defaults = _load_default_alert_rules()
    data = loki_alert_rules_to_configmap_data(defaults)

    assert list(data.keys()) == ["loki-alerting-rules.yaml"]
    parsed = yaml.safe_load(data["loki-alerting-rules.yaml"])
    assert parsed["groups"][0]["name"] == "additional-loki-rules"
    assert parsed["groups"][0]["rules"][0]["alert"] == "NovaCellNotResponding"


def test_custom_rules_preserve_defaults():
    defaults = _load_default_alert_rules()
    custom = {
        "custom-rules": {
            "groups": [
                {
                    "name": "custom-loki-rules",
                    "rules": [
                        {
                            "alert": "ExampleAlert",
                            "expr": 'count_over_time({app="example"} |= "error" [5m]) > 0',
                            "for": "5m",
                            "labels": {"severity": "warning"},
                            "annotations": {"summary": "Example alert"},
                        }
                    ],
                }
            ]
        }
    }

    merged = {**defaults, **custom}
    data = loki_alert_rules_to_configmap_data(merged)

    assert set(data.keys()) == {"loki-alerting-rules.yaml", "custom-rules.yaml"}
    assert (
        yaml.safe_load(data["loki-alerting-rules.yaml"])
        == defaults["loki-alerting-rules"]
    )
    assert yaml.safe_load(data["custom-rules.yaml"]) == custom["custom-rules"]


@pytest.mark.parametrize(
    "key,expected_filename",
    [
        ("custom-rules", "custom-rules.yaml"),
        ("custom-rules.yaml", "custom-rules.yaml"),
        ("custom-rules.yml", "custom-rules.yml"),
    ],
)
def test_filename_normalization(key, expected_filename):
    rules = {
        key: {
            "groups": [
                {
                    "name": "g",
                    "rules": [],
                }
            ]
        }
    }
    data = loki_alert_rules_to_configmap_data(rules)
    assert list(data.keys()) == [expected_filename]


def test_null_entry_omits_default_ruleset():
    defaults = _load_default_alert_rules()
    merged = {**defaults, "loki-alerting-rules": None}
    assert loki_alert_rules_to_configmap_data(merged) == {}


def test_escapes_go_templates_for_helm_tpl_and_unwraps_ansible_types():
    group = AnsibleMapping()
    group[AnsibleUnicode("name")] = AnsibleUnicode("templated-rules")
    rule = AnsibleMapping()
    rule[AnsibleUnicode("alert")] = AnsibleUnicode("PodErrors")
    rule[AnsibleUnicode("expr")] = AnsibleUnicode(
        'count_over_time({app="nova"} |= "ERROR" [5m]) > 0'
    )
    annotations = AnsibleMapping()
    annotations[AnsibleUnicode("summary")] = wrap_var(
        "Errors on {{ $labels.pod }}: {{ $value }}"
    )
    rule[AnsibleUnicode("annotations")] = annotations
    group[AnsibleUnicode("rules")] = AnsibleSequence([rule])

    ruleset = AnsibleMapping()
    ruleset[AnsibleUnicode("groups")] = AnsibleSequence([group])

    data = loki_alert_rules_to_configmap_data(
        AnsibleMapping({AnsibleUnicode("templated"): ruleset})
    )

    rendered = data["templated.yaml"]
    assert "Errors on {{ `{{` }} $labels.pod }}: {{ `{{` }} $value }}" in rendered

    unescaped = loki_alert_rules_to_configmap_data(
        {"templated": ruleset}, escape_helm_tpl=False
    )
    assert "Errors on {{ $labels.pod }}: {{ $value }}" in unescaped["templated.yaml"]


@pytest.mark.parametrize(
    "bad_input",
    [
        [],
        "not-a-mapping",
        {"": {"groups": []}},
        {"../escape": {"groups": []}},
        {"nested/path": {"groups": []}},
        {"bad space": {"groups": []}},
        {"foo": {"groups": []}, "foo.yaml": {"groups": []}},
        {"foo": None, "foo.yaml": {"groups": []}},
        {"raw-string": "groups:\n  - name: raw\n    rules: []\n"},
        {"missing-groups": {}},
        {"groups-not-list": {"groups": {}}},
        {"group-not-mapping": {"groups": ["bad"]}},
        {"group-missing-name": {"groups": [{"rules": []}]}},
        {"group-missing-rules": {"groups": [{"name": "g"}]}},
        {"group-rules-not-list": {"groups": [{"name": "g", "rules": {}}]}},
    ],
)
def test_invalid_inputs_raise_filter_error(bad_input):
    with pytest.raises(AnsibleFilterError):
        loki_alert_rules_to_configmap_data(bad_input)
