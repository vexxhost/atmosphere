# Copyright (c) 2026 VEXXHOST, Inc.
# SPDX-License-Identifier: Apache-2.0

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import re
from collections.abc import Mapping

import yaml
from ansible.errors import AnsibleFilterError

DOCUMENTATION = """
  name: loki_alert_rules_to_configmap_data
  short_description: Serialize structured Loki alert rules to ConfigMap data
  version_added: 1.0.0
  description:
    - Convert a mapping of Loki alert rulesets into a mapping of ConfigMap
      filenames to YAML strings suitable for mounting into the Loki ruler.
    - Escapes C({{) sequences so Prometheus/Loki alert templates survive the
      Helm C(tpl) pass performed by the Loki chart's C(extraObjects) template.
  options:
    _input:
      description:
        - Mapping of ruleset names to structured Loki rule objects (each
          containing a C(groups) list). Entries with a C(null) value are
          omitted.
      type: dict
      required: true
    escape_helm_tpl:
      description:
        - Escape C({{) as C({{ `{{` }}) so Go template expressions in alert
          annotations and labels pass literally through Helm's C(tpl).
      type: bool
      default: true
  author:
    - VEXXHOST, Inc.
"""

EXAMPLES = """
- name: Build ConfigMap data from structured Loki alert rules
  ansible.builtin.debug:
    msg: >-
      {{ (_loki_default_alert_rules | combine(loki_alert_rules))
         | vexxhost.atmosphere.loki_alert_rules_to_configmap_data }}
"""

RETURN = """
  _value:
    description: Mapping of ConfigMap filenames to serialized YAML rule strings.
    type: dict
"""

_CONFIGMAP_KEY_RE = re.compile(r"^[-._a-zA-Z0-9]+$")


def _to_plain(value):
    """Unwrap Ansible container/string subclasses into plain Python objects."""
    if isinstance(value, Mapping):
        return {str(k): _to_plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_to_plain(item) for item in value]
    if isinstance(value, str):
        return str(value)
    return value


def _normalize_filename(name):
    if not isinstance(name, str) or not name:
        raise AnsibleFilterError(
            "Loki alert ruleset key must be a non-empty string, got %r" % (name,)
        )

    filename = name if name.endswith((".yaml", ".yml")) else "%s.yaml" % name
    if filename in (".", "..") or not _CONFIGMAP_KEY_RE.match(filename):
        raise AnsibleFilterError(
            "Invalid Loki alert rule filename %r: must be a valid Kubernetes ConfigMap key"
            % (filename,)
        )
    return filename


def _validate_ruleset(name, ruleset):
    if not isinstance(ruleset, Mapping):
        raise AnsibleFilterError(
            "Loki alert ruleset %r must be a mapping with a 'groups' list, got %s"
            % (name, type(ruleset).__name__)
        )

    groups = ruleset.get("groups")
    if not isinstance(groups, list):
        raise AnsibleFilterError(
            "Loki alert ruleset %r must define 'groups' as a list" % (name,)
        )

    for idx, group in enumerate(groups):
        if not isinstance(group, Mapping):
            raise AnsibleFilterError(
                "Loki alert ruleset %r group[%d] must be a mapping" % (name, idx)
            )
        group_name = group.get("name")
        if not isinstance(group_name, str) or not group_name:
            raise AnsibleFilterError(
                "Loki alert ruleset %r group[%d] must define a non-empty string 'name'"
                % (name, idx)
            )
        rules = group.get("rules")
        if not isinstance(rules, list):
            raise AnsibleFilterError(
                "Loki alert ruleset %r group %r must define 'rules' as a list"
                % (name, group_name)
            )


def loki_alert_rules_to_configmap_data(rulesets, escape_helm_tpl=True):
    if not isinstance(rulesets, Mapping):
        raise AnsibleFilterError(
            "loki_alert_rules_to_configmap_data requires a mapping, got %s"
            % type(rulesets).__name__
        )

    data = {}
    seen_filenames = set()
    for name, ruleset in rulesets.items():
        filename = _normalize_filename(name)
        if filename in seen_filenames:
            raise AnsibleFilterError(
                "Duplicate Loki alert rule filename %r (from key %r)" % (filename, name)
            )
        seen_filenames.add(filename)
        if ruleset is None:
            continue

        _validate_ruleset(name, ruleset)
        rendered = yaml.safe_dump(
            _to_plain(ruleset),
            sort_keys=False,
            default_flow_style=False,
            allow_unicode=True,
            width=4096,
        )
        if escape_helm_tpl:
            rendered = rendered.replace("{{", "{{ `{{` }}")
        data[filename] = rendered

    return data


class FilterModule(object):
    def filters(self):
        return {
            "loki_alert_rules_to_configmap_data": loki_alert_rules_to_configmap_data
        }
