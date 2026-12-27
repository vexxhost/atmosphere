package loki

import (
	_ "embed"
	"fmt"
	"os"
	"strings"
	"testing"

	"github.com/goccy/go-yaml"
	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
	"helm.sh/helm/v3/pkg/chart/loader"
	"helm.sh/helm/v3/pkg/chartutil"
	"helm.sh/helm/v3/pkg/engine"
	appsv1 "k8s.io/api/apps/v1"
	corev1 "k8s.io/api/core/v1"
	k8syaml "k8s.io/apimachinery/pkg/util/yaml"
)

var (
	//go:embed vars/main.yml
	varsFile []byte
	vars     Vars
)

type RuleGroup struct {
	Name  string           `yaml:"name"`
	Rules []map[string]any `yaml:"rules"`
}

type Ruleset struct {
	Groups []RuleGroup `yaml:"groups"`
}

type Vars struct {
	DefaultAlertRules map[string]Ruleset `yaml:"_loki_default_alert_rules"`
	HelmValues        map[string]any     `yaml:"_loki_helm_values"`
}

func TestMain(m *testing.M) {
	if err := yaml.UnmarshalWithOptions(varsFile, &vars); err != nil {
		fmt.Fprintf(os.Stderr, "failed to unmarshal roles/loki/vars/main.yml: %v\n", err)
		os.Exit(1)
	}

	os.Exit(m.Run())
}

func TestDefaultAlertRulesStructure(t *testing.T) {
	ruleset, ok := vars.DefaultAlertRules["loki-alerting-rules"]
	require.True(t, ok)
	require.NotEmpty(t, ruleset.Groups)
	require.NotEmpty(t, ruleset.Groups[0].Rules)
	assert.Equal(t, "NovaCellNotResponding", ruleset.Groups[0].Rules[0]["alert"])
}

func cloneMap(t *testing.T, src map[string]any) map[string]any {
	t.Helper()
	raw, err := yaml.Marshal(src)
	require.NoError(t, err)
	var dst map[string]any
	require.NoError(t, yaml.Unmarshal(raw, &dst))
	return dst
}

func replaceImagePlaceholders(v any) any {
	switch val := v.(type) {
	case map[string]any:
		out := make(map[string]any, len(val))
		for k, item := range val {
			out[k] = replaceImagePlaceholders(item)
		}
		return out
	case []any:
		out := make([]any, len(val))
		for i, item := range val {
			out[i] = replaceImagePlaceholders(item)
		}
		return out
	case string:
		if strings.Contains(val, "atmosphere_images") {
			return "example"
		}
		return val
	default:
		return v
	}
}

func TestLokiChartRendersCombinedAlertRulesConfigMap(t *testing.T) {
	chart, err := loader.Load("../../charts/loki")
	require.NoError(t, err)

	vals := replaceImagePlaceholders(cloneMap(t, vars.HelmValues)).(map[string]any)

	// Verify roles/loki/vars/main.yml wires extraObjects[0] through the filter plugin
	extraObjects, ok := vals["extraObjects"].([]any)
	require.True(t, ok, "expected _loki_helm_values.extraObjects to be a list")
	require.Len(t, extraObjects, 1)

	cmObj, ok := extraObjects[0].(map[string]any)
	require.True(t, ok)
	assert.Equal(t, "ConfigMap", cmObj["kind"])
	dataExpr, ok := cmObj["data"].(string)
	require.True(t, ok, "expected extraObjects[0].data to be an Ansible template expression")
	assert.Contains(t, dataExpr, "_loki_default_alert_rules")
	assert.Contains(t, dataExpr, "loki_alert_rules_to_configmap_data")
	assert.Contains(t, dataExpr, "overrides=loki_alert_rules")

	// Substitute the filter output for extraObjects[0].data and render the real chart
	defaultYAML, err := yaml.Marshal(vars.DefaultAlertRules["loki-alerting-rules"])
	require.NoError(t, err)

	customRuleYAML := strings.ReplaceAll(`groups:
  - name: custom-rules
    rules:
      - alert: CustomPodError
        expr: 'count_over_time({app="nova"} |= "ERROR" | line_format "{{.msg}}" [5m]) > 0'
        labels:
          severity: warning
        annotations:
          summary: "Errors on {{ $labels.pod }}: {{ $value }}"
`, "{{", "{{ `{{` }}")

	cmObj["data"] = map[string]any{
		"loki-alerting-rules.yaml": strings.ReplaceAll(string(defaultYAML), "{{", "{{ `{{` }}"),
		"custom-rules.yaml":        customRuleYAML,
	}

	renderVals, err := chartutil.ToRenderValues(
		chart,
		vals,
		chartutil.ReleaseOptions{Name: "loki", Namespace: "monitoring"},
		chartutil.DefaultCapabilities,
	)
	require.NoError(t, err)

	rendered, err := engine.Render(chart, renderVals)
	require.NoError(t, err)

	extraManifest, ok := rendered["loki/templates/extra-manifests.yaml"]
	require.True(t, ok, "expected extra-manifests.yaml to be rendered")

	var cm corev1.ConfigMap
	require.NoError(t, k8syaml.Unmarshal([]byte(extraManifest), &cm))
	assert.Equal(t, "loki-alerting-rules", cm.Name)
	assert.Equal(t, "atmosphere", cm.Labels["loki_rule"])
	require.Contains(t, cm.Data, "loki-alerting-rules.yaml")
	require.Contains(t, cm.Data, "custom-rules.yaml")

	var defaultParsed Ruleset
	require.NoError(t, yaml.Unmarshal([]byte(cm.Data["loki-alerting-rules.yaml"]), &defaultParsed))
	assert.Equal(t, "NovaCellNotResponding", defaultParsed.Groups[0].Rules[0]["alert"])
	var octaviaRules []map[string]any
	for _, group := range defaultParsed.Groups {
		if group.Name == "octavia-health-manager" {
			octaviaRules = group.Rules
		}
	}
	require.Len(t, octaviaRules, 3)
	for _, rule := range octaviaRules {
		assert.Contains(t, rule["expr"], "sum by (pod_namespace)")
		annotations := rule["annotations"].(map[string]any)
		assert.Contains(t, annotations["description"], "{{ $value }}")
		assert.Contains(t, annotations["runbook_url"], "#"+strings.ToLower(rule["alert"].(string)))
	}

	var customParsed Ruleset
	require.NoError(t, yaml.Unmarshal([]byte(cm.Data["custom-rules.yaml"]), &customParsed))
	assert.Equal(t, "CustomPodError", customParsed.Groups[0].Rules[0]["alert"])
	assert.Equal(
		t,
		`count_over_time({app="nova"} |= "ERROR" | line_format "{{.msg}}" [5m]) > 0`,
		customParsed.Groups[0].Rules[0]["expr"],
	)
	annotations, ok := customParsed.Groups[0].Rules[0]["annotations"].(map[string]any)
	require.True(t, ok)
	assert.Equal(t, "Errors on {{ $labels.pod }}: {{ $value }}", annotations["summary"])

	stsManifest, ok := rendered["loki/templates/single-binary/statefulset.yaml"]
	require.True(t, ok, "expected single-binary statefulset to be rendered")
	var sts appsv1.StatefulSet
	require.NoError(t, k8syaml.Unmarshal([]byte(stsManifest), &sts))

	var foundMount bool
	for _, vm := range sts.Spec.Template.Spec.Containers[0].VolumeMounts {
		if vm.Name == "rules" && vm.MountPath == "/var/loki/rulestorage/fake" {
			foundMount = true
		}
	}
	assert.True(t, foundMount, "expected Loki singleBinary container to mount rules ConfigMap")

	var foundVolume bool
	for _, vol := range sts.Spec.Template.Spec.Volumes {
		if vol.Name == "rules" && vol.ConfigMap != nil && vol.ConfigMap.Name == "loki-alerting-rules" {
			foundVolume = true
		}
	}
	assert.True(t, foundVolume, "expected Loki singleBinary pod to reference loki-alerting-rules ConfigMap")
}
