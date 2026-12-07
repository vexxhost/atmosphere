# `barbican`

## Policy defaults

Atmosphere enables Barbican's current policy defaults (`[oslo_policy] enforce_new_defaults = true`). With the built-in rules, access to project secrets and containers follows Keystone default roles (`admin`, `member`, and `reader`) instead of the deprecated legacy Barbican roles (`creator`, `observer`, `audit`).

Before upgrading, review any custom Barbican policies and confirm users and service workflows relying on legacy `creator`, `observer`, or `audit` roles have been assigned the corresponding Keystone default roles. Custom rules set through `barbican_helm_values.conf.policy` still apply.
