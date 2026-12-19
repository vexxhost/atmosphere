# Copyright (c) 2026 VEXXHOST, Inc.
# SPDX-License-Identifier: Apache-2.0

import os

import pytest
import yaml
from ansible.errors import AnsibleFilterError
from ansible.parsing.dataloader import DataLoader
from ansible.parsing.vault import VaultLib, VaultSecret
from ansible.parsing.yaml.objects import AnsibleMapping, AnsibleSequence, AnsibleUnicode
from ansible.template import Templar
from ansible_collections.vexxhost.atmosphere.plugins.filter.loki import (
    FilterModule,
    loki_alert_rules_to_configmap_data,
)

try:
    from ansible.parsing.vault import VaultSecretsContext
except ImportError:
    VaultSecretsContext = None

try:
    from ansible.template import trust_as_template
except ImportError:
    from ansible.utils.unsafe_proxy import wrap_var

    def trust_as_template(value):
        return value

else:

    def wrap_var(value):
        return value


ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
LOKI_VARS = os.path.join(ROOT, "roles", "loki", "vars", "main.yml")


def _load_default_alert_rules():
    return DataLoader().load_from_file(LOKI_VARS)["_loki_default_alert_rules"]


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
    octavia = next(g for g in parsed["groups"] if g["name"] == "octavia-health-manager")
    for rule in octavia["rules"]:
        assert "{{ `{{` }} $value }}" in rule["annotations"]["description"]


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
                        },
                        {
                            "record": "loki:example_errors:rate5m",
                            "expr": 'sum(rate({app="example"} |= "error" [5m]))',
                        },
                    ],
                }
            ]
        }
    }

    data = loki_alert_rules_to_configmap_data(
        defaults, overrides=custom, escape_helm_tpl=False
    )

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


@pytest.mark.parametrize(
    "override_key", ["loki-alerting-rules", "loki-alerting-rules.yaml"]
)
def test_override_and_disable_default_ruleset_with_or_without_extension(override_key):
    defaults = _load_default_alert_rules()

    disabled = loki_alert_rules_to_configmap_data(
        defaults, overrides={override_key: None}
    )
    assert disabled == {}

    replacement = {
        "groups": [
            {
                "name": "replacement-rules",
                "rules": [
                    {
                        "alert": "ReplacementAlert",
                        "expr": 'count_over_time({app="nova"} |= "error" [1m]) > 0',
                    }
                ],
            }
        ]
    }
    replaced = loki_alert_rules_to_configmap_data(
        defaults, overrides={override_key: replacement}
    )
    assert list(replaced.keys()) == ["loki-alerting-rules.yaml"]
    assert yaml.safe_load(replaced["loki-alerting-rules.yaml"]) == replacement


def test_overrides_none_preserves_defaults():
    defaults = _load_default_alert_rules()
    assert loki_alert_rules_to_configmap_data(
        defaults, overrides=None
    ) == loki_alert_rules_to_configmap_data(defaults)


def test_escapes_go_templates_and_unwraps_ansible_unsafe_and_vault_types(monkeypatch):
    secrets = [("default", VaultSecret(b"test-vault-pass"))]
    if VaultSecretsContext is not None:
        monkeypatch.setattr(
            VaultSecretsContext, "_current", VaultSecretsContext(secrets)
        )
    ciphertext = VaultLib(secrets).encrypt(b"secret-token").decode()
    loader = DataLoader()
    loader.set_vault_secrets(secrets)
    vault_doc = "val: !vault |\n" + "\n".join(
        "  " + line for line in ciphertext.splitlines()
    )
    vault_val = loader.load(vault_doc)["val"]

    group = AnsibleMapping()
    group[AnsibleUnicode("name")] = AnsibleUnicode("templated-rules")
    rule = AnsibleMapping()
    rule[AnsibleUnicode("alert")] = AnsibleUnicode("PodErrors")
    rule[AnsibleUnicode("expr")] = wrap_var(
        'count_over_time({app="nova"} |= "ERROR" | line_format "{{.msg}}" [5m]) > 0\n'
    )
    annotations = AnsibleMapping()
    annotations[wrap_var("summary")] = wrap_var(
        "Errors on {{- $labels.pod }} (`{{ $value }}`)"
    )
    annotations[AnsibleUnicode("token_hint")] = vault_val
    rule[AnsibleUnicode("annotations")] = annotations
    group[AnsibleUnicode("rules")] = AnsibleSequence([rule])

    ruleset = AnsibleMapping()
    ruleset[AnsibleUnicode("groups")] = AnsibleSequence([group])

    data = loki_alert_rules_to_configmap_data(
        AnsibleMapping({wrap_var("templated"): ruleset})
    )
    unescaped = loki_alert_rules_to_configmap_data(
        {"templated": ruleset}, escape_helm_tpl=False
    )

    rendered = data["templated.yaml"]
    assert "Errors on {{ `{{` }}- $labels.pod }} (`{{ `{{` }} $value }}`)" in rendered
    assert 'line_format "{{ `{{` }}.msg}}"' in rendered
    assert "token_hint: secret-token" in rendered

    # Verify escaped output survives a second Ansible Templar pass without error
    templar = Templar(loader=DataLoader(), variables={"rendered": rendered})
    assert templar.template(trust_as_template("{{ rendered }}")) == rendered

    assert (
        "Errors on {{- $labels.pod }} (`{{ $value }}`)" in unescaped["templated.yaml"]
    )


def test_accepts_tuples_for_groups_and_rules():
    rules = {
        "tuple-rules": {
            "groups": (
                {
                    "name": "g1",
                    "rules": (
                        {
                            "alert": "TupleAlert",
                            "expr": 'count_over_time({app="x"}[1m]) > 0',
                        },
                    ),
                },
            )
        }
    }
    data = loki_alert_rules_to_configmap_data(rules)
    parsed = yaml.safe_load(data["tuple-rules.yaml"])
    assert parsed["groups"][0]["rules"][0]["alert"] == "TupleAlert"


def test_duplicate_filename_in_overrides_names_both_keys():
    defaults = _load_default_alert_rules()
    with pytest.raises(AnsibleFilterError, match=r"foo.*foo\.yaml"):
        loki_alert_rules_to_configmap_data(
            defaults,
            overrides={"foo": {"groups": []}, "foo.yaml": {"groups": []}},
        )


@pytest.mark.parametrize(
    "bad_input",
    [
        [],
        "not-a-mapping",
        {"": {"groups": []}},
        {123: {"groups": []}},
        {True: {"groups": []}},
        {".": {"groups": []}},
        {"..": {"groups": []}},
        {"..data": {"groups": []}},
        {".hidden": {"groups": []}},
        {".yaml": {"groups": []}},
        {"a" * 249: {"groups": []}},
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
        {"group-empty-name": {"groups": [{"name": "", "rules": []}]}},
        {
            "duplicate-group-name": {
                "groups": [
                    {"name": "dup", "rules": []},
                    {"name": "dup", "rules": []},
                ]
            }
        },
        {"group-missing-rules": {"groups": [{"name": "g"}]}},
        {"group-rules-not-list": {"groups": [{"name": "g", "rules": {}}]}},
        {"rule-not-mapping": {"groups": [{"name": "g", "rules": ["bad"]}]}},
        {
            "rule-missing-expr": {
                "groups": [{"name": "g", "rules": [{"alert": "NoExpr"}]}]
            }
        },
        {
            "rule-missing-alert-and-record": {
                "groups": [{"name": "g", "rules": [{"expr": "vector(1)"}]}]
            }
        },
        {
            "unsupported-bytes": {
                "groups": [
                    {
                        "name": "g",
                        "rules": [
                            {
                                "alert": "A",
                                "expr": "vector(1)",
                                "annotations": {"raw": b"bytes"},
                            }
                        ],
                    }
                ]
            }
        },
        {
            "unsupported-set": {
                "groups": [
                    {
                        "name": "g",
                        "rules": [
                            {
                                "alert": "A",
                                "expr": "vector(1)",
                                "annotations": {"raw": {"a", "b"}},
                            }
                        ],
                    }
                ]
            }
        },
        {
            "non-string-nested-key": {
                "groups": [
                    {
                        "name": "g",
                        "rules": [
                            {
                                "alert": "A",
                                "expr": "vector(1)",
                                "labels": {True: "yes"},
                            }
                        ],
                    }
                ]
            }
        },
    ],
)
def test_invalid_inputs_raise_filter_error(bad_input):
    with pytest.raises(AnsibleFilterError):
        loki_alert_rules_to_configmap_data(bad_input)


def test_invalid_overrides_type_raises_filter_error():
    with pytest.raises(AnsibleFilterError):
        loki_alert_rules_to_configmap_data({}, overrides=["not-a-mapping"])
