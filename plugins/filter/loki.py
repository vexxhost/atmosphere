# Copyright (c) 2026 VEXXHOST, Inc.
# SPDX-License-Identifier: Apache-2.0

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import re
from collections.abc import Mapping

import yaml
from ansible.errors import AnsibleFilterError

try:
    from ansible.parsing.vault import EncryptedString as _EncryptedString
except ImportError:
    _EncryptedString = ()

try:
    # Present on ansible-core >= 2.19 (Data Tagging), where plain str values
    # returned by filters are untrusted by default and unsafe_proxy is slated
    # for deprecation.
    from ansible.template import trust_as_template as _trust_as_template  # noqa: F401
except ImportError:
    from ansible.utils.unsafe_proxy import wrap_var as _mark_untrusted
else:

    def _mark_untrusted(value):
        return value


DOCUMENTATION = """
  name: loki_alert_rules_to_configmap_data
  short_description: Serialize structured Loki alert rules to ConfigMap data
  version_added: 1.0.0
  description:
    - Convert a mapping of Loki alert rulesets into a mapping of ConfigMap
      filenames to YAML strings suitable for mounting into the Loki ruler.
    - Optionally merges an C(overrides) mapping by normalized filename so
      keys with or without a C(.yaml) suffix override or disable matching
      default rulesets cleanly.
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
    overrides:
      description:
        - Optional mapping of custom rulesets merged on top of the input by
          normalized filename. Setting a key to C(null) omits that ruleset.
      type: dict
      default: null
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
      {{ _loki_default_alert_rules
         | vexxhost.atmosphere.loki_alert_rules_to_configmap_data(
             overrides=loki_alert_rules) }}
"""

RETURN = """
  _value:
    description: Mapping of ConfigMap filenames to serialized YAML rule strings.
    type: dict
"""

_CONFIGMAP_KEY_RE = re.compile(r"^[-._a-zA-Z0-9]+$")
_MAX_CONFIGMAP_KEY_LENGTH = 253


def _is_encrypted_str(value):
    return bool(getattr(value, "__ENCRYPTED__", False)) or (
        bool(_EncryptedString) and isinstance(value, _EncryptedString)
    )


def _is_str_like(value):
    return isinstance(value, str) or _is_encrypted_str(value)


def _unwrap_str(value):
    """Convert str subclasses (including AnsibleUnsafeText on <2.19) to plain str."""
    if _is_encrypted_str(value):
        return str.__str__(str(value))
    return str.__str__(value)


def _to_plain(value):
    """Unwrap Ansible container/string subclasses into plain Python objects."""
    if _is_encrypted_str(value):
        return _unwrap_str(value)
    if isinstance(value, Mapping):
        plain = {}
        for k, v in value.items():
            if not _is_str_like(k):
                raise AnsibleFilterError(
                    "Loki alert rule mapping keys must be strings, got %s (%r)"
                    % (type(k).__name__, k)
                )
            plain_key = _unwrap_str(k)
            if plain_key in plain:
                raise AnsibleFilterError(
                    "Duplicate Loki alert rule mapping key %r" % (plain_key,)
                )
            plain[plain_key] = _to_plain(v)
        return plain
    if isinstance(value, (list, tuple)):
        return [_to_plain(item) for item in value]
    if isinstance(value, str):
        return _unwrap_str(value)
    if isinstance(value, (bytes, bytearray, set, frozenset)):
        raise AnsibleFilterError(
            "Unsupported value type %s in Loki alert rules" % type(value).__name__
        )
    return value


def _normalize_filename(name):
    if not _is_str_like(name):
        raise AnsibleFilterError(
            "Loki alert ruleset key must be a non-empty string, got %r" % (name,)
        )

    raw_name = _unwrap_str(name)
    if not raw_name:
        raise AnsibleFilterError(
            "Loki alert ruleset key must be a non-empty string, got %r" % (name,)
        )

    filename = (
        raw_name if raw_name.endswith((".yaml", ".yml")) else "%s.yaml" % raw_name
    )
    if (
        filename.startswith(".")
        or len(filename) > _MAX_CONFIGMAP_KEY_LENGTH
        or not _CONFIGMAP_KEY_RE.fullmatch(filename)
    ):
        raise AnsibleFilterError(
            "Invalid Loki alert rule filename %r: must be a valid non-dotfile "
            "Kubernetes ConfigMap key (1-%d chars matching [-._a-zA-Z0-9])"
            % (filename, _MAX_CONFIGMAP_KEY_LENGTH)
        )
    return filename


def _normalize_rulesets_map(rulesets, label):
    if not isinstance(rulesets, Mapping):
        raise AnsibleFilterError(
            "%s must be a mapping, got %s" % (label, type(rulesets).__name__)
        )

    normalized = {}
    source_keys = {}
    for name, ruleset in rulesets.items():
        filename = _normalize_filename(name)
        if filename in normalized:
            raise AnsibleFilterError(
                "Duplicate Loki alert rule filename %r from keys %r and %r"
                % (filename, source_keys[filename], _unwrap_str(name))
            )
        normalized[filename] = ruleset
        source_keys[filename] = _unwrap_str(name)
    return normalized


def _validate_ruleset(name, ruleset):
    if not isinstance(ruleset, Mapping):
        raise AnsibleFilterError(
            "Loki alert ruleset %r must be a mapping with a 'groups' list, got %s"
            % (name, type(ruleset).__name__)
        )

    groups = ruleset.get("groups")
    if not isinstance(groups, (list, tuple)):
        raise AnsibleFilterError(
            "Loki alert ruleset %r must define 'groups' as a list" % (name,)
        )

    seen_group_names = set()
    for idx, group in enumerate(groups):
        if not isinstance(group, Mapping):
            raise AnsibleFilterError(
                "Loki alert ruleset %r group[%d] must be a mapping" % (name, idx)
            )
        group_name = group.get("name")
        if not _is_str_like(group_name) or not _unwrap_str(group_name):
            raise AnsibleFilterError(
                "Loki alert ruleset %r group[%d] must define a non-empty string 'name'"
                % (name, idx)
            )
        plain_group_name = _unwrap_str(group_name)
        if plain_group_name in seen_group_names:
            raise AnsibleFilterError(
                "Duplicate group name %r in Loki alert ruleset %r"
                % (plain_group_name, name)
            )
        seen_group_names.add(plain_group_name)

        rules = group.get("rules")
        if not isinstance(rules, (list, tuple)):
            raise AnsibleFilterError(
                "Loki alert ruleset %r group %r must define 'rules' as a list"
                % (name, plain_group_name)
            )
        for rule_idx, rule in enumerate(rules):
            if not isinstance(rule, Mapping):
                raise AnsibleFilterError(
                    "Loki alert ruleset %r group %r rule[%d] must be a mapping"
                    % (name, plain_group_name, rule_idx)
                )
            expr = rule.get("expr")
            if not _is_str_like(expr) or not _unwrap_str(expr):
                raise AnsibleFilterError(
                    "Loki alert ruleset %r group %r rule[%d] must define a non-empty string 'expr'"
                    % (name, plain_group_name, rule_idx)
                )
            has_alert = _is_str_like(rule.get("alert")) and bool(
                _unwrap_str(rule.get("alert"))
            )
            has_record = _is_str_like(rule.get("record")) and bool(
                _unwrap_str(rule.get("record"))
            )
            if not has_alert and not has_record:
                raise AnsibleFilterError(
                    "Loki alert ruleset %r group %r rule[%d] must define a non-empty string 'alert' or 'record'"
                    % (name, plain_group_name, rule_idx)
                )


def loki_alert_rules_to_configmap_data(rulesets, overrides=None, escape_helm_tpl=True):
    merged = _normalize_rulesets_map(rulesets, "loki_alert_rules_to_configmap_data")
    if overrides is not None:
        merged.update(_normalize_rulesets_map(overrides, "overrides"))

    data = {}
    for filename, ruleset in merged.items():
        if ruleset is None:
            continue

        _validate_ruleset(filename, ruleset)
        rendered = yaml.safe_dump(
            _to_plain(ruleset),
            sort_keys=False,
            default_flow_style=False,
            allow_unicode=True,
            width=4096,
        )
        if escape_helm_tpl:
            rendered = _mark_untrusted(rendered.replace("{{", "{{ `{{` }}"))
        data[filename] = rendered

    return data


class FilterModule(object):
    def filters(self):
        return {
            "loki_alert_rules_to_configmap_data": loki_alert_rules_to_configmap_data
        }
