package loki

import (
	_ "embed"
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
	k8syaml "sigs.k8s.io/yaml"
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
	t := &testing.T{}
	err := yaml.UnmarshalWithOptions(varsFile, &vars)
	require.NoError(t, err)

	code := m.Run()
	os.Exit(code)
}

func TestDefaultAlertRulesStructure(t *testing.T) {
	ruleset, ok := vars.DefaultAlertRules["loki-alerting-rules"]
	require.True(t, ok)
	require.NotEmpty(t, ruleset.Groups)
	require.NotEmpty(t, ruleset.Groups[0].Rules)
	assert.Equal(t, "NovaCellNotResponding", ruleset.Groups[0].Rules[0]["alert"])
}

func TestLokiChartRendersCombinedAlertRulesConfigMap(t *testing.T) {
	chart, err := loader.Load("../../charts/loki")
	require.NoError(t, err)

	defaultYAML, err := yaml.Marshal(vars.DefaultAlertRules["loki-alerting-rules"])
	require.NoError(t, err)

	customRuleYAML := strings.ReplaceAll(`groups:
  - name: custom-rules
    rules:
      - alert: CustomPodError
        expr: 'count_over_time({app="nova"} |= "ERROR" [5m]) > 0'
        labels:
          severity: warning
        annotations:
          summary: "Errors on {{ $labels.pod }}: {{ $value }}"
`, "{{", "{{ `{{` }}")

	vals := map[string]any{
		"deploymentMode": "SingleBinary",
		"loki": map[string]any{
			"auth_enabled": false,
			"commonConfig": map[string]any{"replication_factor": 1},
			"storage":      map[string]any{"type": "filesystem"},
			"schemaConfig": map[string]any{
				"configs": []any{
					map[string]any{
						"from":         "2024-04-01",
						"store":        "tsdb",
						"object_store": "filesystem",
						"schema":       "v13",
						"index": map[string]any{
							"prefix": "index_",
							"period": "24h",
						},
					},
				},
			},
		},
		"singleBinary": map[string]any{
			"replicas": 1,
			"extraVolumeMounts": []any{
				map[string]any{
					"name":      "rules",
					"mountPath": "/var/loki/rulestorage/fake",
				},
			},
			"extraVolumes": []any{
				map[string]any{
					"name": "rules",
					"configMap": map[string]any{
						"name": "loki-alerting-rules",
					},
				},
			},
		},
		"write":      map[string]any{"replicas": 0},
		"read":       map[string]any{"replicas": 0},
		"backend":    map[string]any{"replicas": 0},
		"lokiCanary": map[string]any{"enabled": false},
		"test":       map[string]any{"enabled": false},
		"extraObjects": []any{
			map[string]any{
				"apiVersion": "v1",
				"kind":       "ConfigMap",
				"metadata": map[string]any{
					"name": "loki-alerting-rules",
					"labels": map[string]any{
						"loki_rule": "atmosphere",
					},
				},
				"data": map[string]any{
					"loki-alerting-rules.yaml": string(defaultYAML),
					"custom-rules.yaml":        customRuleYAML,
				},
			},
		},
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

	var customParsed Ruleset
	require.NoError(t, yaml.Unmarshal([]byte(cm.Data["custom-rules.yaml"]), &customParsed))
	assert.Equal(t, "CustomPodError", customParsed.Groups[0].Rules[0]["alert"])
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
}
