package keepalived

import (
	_ "embed"
	"os"
	"regexp"
	"strings"
	"testing"

	"github.com/goccy/go-yaml"
	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
)

var (
	//go:embed defaults/main.yml
	defaultsFile []byte
	//go:embed tasks/main.yml
	tasksFile []byte

	defaults map[string]interface{}
	tasks    []map[string]interface{}

	trailingCommaRe = regexp.MustCompile(`,\s*([}\]])`)
)

type podDependency struct {
	RequireSameNode bool              `yaml:"requireSameNode"`
	Labels          map[string]string `yaml:"labels"`
}

func TestMain(m *testing.M) {
	t := &testing.T{}

	err := yaml.UnmarshalWithOptions(defaultsFile, &defaults, yaml.Strict())
	require.NoError(t, err)

	err = yaml.UnmarshalWithOptions(tasksFile, &tasks, yaml.Strict())
	require.NoError(t, err)

	code := m.Run()
	os.Exit(code)
}

func getTaskByName(name string) map[string]interface{} {
	for _, t := range tasks {
		if t["name"] == name {
			return t
		}
	}
	return nil
}

func normalizeWS(s string) string {
	return strings.Join(strings.Fields(s), " ")
}

func parseDefaultPodDependencyMap(t *testing.T, raw string) (map[string][]podDependency, string) {
	t.Helper()

	trimmed := strings.TrimSpace(raw)
	require.True(t, strings.HasPrefix(trimmed, "{{") && strings.HasSuffix(trimmed, "}}"),
		"expected standalone Jinja expression")

	body := strings.TrimSpace(strings.TrimSuffix(strings.TrimPrefix(trimmed, "{{"), "}}"))
	parts := strings.SplitN(body, " if ", 2)
	require.Len(t, parts, 2, "expected '<mapping> if <condition> else {}' expression")

	mappingStr := trailingCommaRe.ReplaceAllString(strings.TrimSpace(parts[0]), "$1")
	var parsed map[string][]podDependency
	err := yaml.UnmarshalWithOptions([]byte(mappingStr), &parsed, yaml.Strict())
	require.NoError(t, err, "failed to parse keepalived_pod_dependency mapping literal")

	return parsed, normalizeWS(parts[1])
}

func TestKeepalivedPodDependencyDefault(t *testing.T) {
	raw, ok := defaults["keepalived_pod_dependency"].(string)
	require.True(t, ok, "keepalived_pod_dependency default must be a Jinja expression string")

	deps, condition := parseDefaultPodDependencyMap(t, raw)
	assert.Equal(t, "keepalived_interface == 'br-ex' else {}", condition)

	expected := map[string][]podDependency{
		"openvswitch": {
			{
				RequireSameNode: true,
				Labels: map[string]string{
					"application": "neutron",
					"component":   "neutron-ovs-agent",
				},
			},
		},
		"ovn": {
			{
				RequireSameNode: true,
				Labels: map[string]string{
					"application": "ovn",
					"component":   "ovn-controller",
				},
			},
		},
	}
	assert.Equal(t, expected, deps)
}

func TestDeployServiceExcludesDaemonSet(t *testing.T) {
	task := getTaskByName("Deploy service")
	require.NotNil(t, task)
	assert.Equal(t, "keepalived_enabled | bool", task["when"])

	k8sTask, ok := task["kubernetes.core.k8s"].(map[string]interface{})
	require.True(t, ok)
	assert.Equal(t, "present", k8sTask["state"])

	defs, ok := k8sTask["definition"].([]interface{})
	require.True(t, ok)
	for _, item := range defs {
		obj, ok := item.(map[string]interface{})
		require.True(t, ok)
		assert.NotEqual(t, "DaemonSet", obj["kind"],
			"DaemonSet must be managed by the separate merge-patch task")
	}
}

func TestDeployDaemonSetConditionalInitAndMergePatch(t *testing.T) {
	task := getTaskByName("Deploy DaemonSet")
	require.NotNil(t, task)
	assert.Equal(t, "keepalived_enabled | bool", task["when"])

	vars, ok := task["vars"].(map[string]interface{})
	require.True(t, ok, "expected task-scoped vars block")

	resolvedDeps, ok := vars["_keepalived_pod_dependencies"].(string)
	require.True(t, ok)
	assert.Equal(t,
		"{{ (keepalived_pod_dependency | default({}, true)).get(atmosphere_network_backend) | default([], true) }}",
		normalizeWS(resolvedDeps),
	)

	depCheckContainers, ok := vars["_keepalived_dep_check_containers"].([]interface{})
	require.True(t, ok)
	require.Len(t, depCheckContainers, 1)

	depCheck, ok := depCheckContainers[0].(map[string]interface{})
	require.True(t, ok)
	assert.Equal(t, "init", depCheck["name"])
	envs, ok := depCheck["env"].([]interface{})
	require.True(t, ok)

	foundDepJSON := false
	for _, e := range envs {
		envMap, ok := e.(map[string]interface{})
		if ok && envMap["name"] == "DEPENDENCY_POD_JSON" {
			foundDepJSON = true
			assert.Equal(t, "{{ _keepalived_pod_dependencies | to_json }}", envMap["value"])
		}
	}
	assert.True(t, foundDepJSON, "DEPENDENCY_POD_JSON env var must be present")

	waitForIP, ok := vars["_keepalived_wait_for_ip_container"].(map[string]interface{})
	require.True(t, ok)
	assert.Equal(t, "wait-for-ip", waitForIP["name"])
	assert.Equal(t, []interface{}{"/bin/wait-for-ip.sh"}, waitForIP["command"])

	k8sTask, ok := task["kubernetes.core.k8s"].(map[string]interface{})
	require.True(t, ok)
	assert.Equal(t, "present", k8sTask["state"])
	assert.Equal(t, []interface{}{"merge"}, k8sTask["merge_type"])

	ds, ok := k8sTask["definition"].(map[string]interface{})
	require.True(t, ok)
	assert.Equal(t, "DaemonSet", ds["kind"])

	spec := ds["spec"].(map[string]interface{})
	tmpl := spec["template"].(map[string]interface{})
	podSpec := tmpl["spec"].(map[string]interface{})

	assert.Equal(t, true, podSpec["hostNetwork"])
	assert.Equal(t, "keepalived", podSpec["serviceAccountName"])

	initContainersExpr, ok := podSpec["initContainers"].(string)
	require.True(t, ok, "initContainers must be computed conditionally")
	assert.Equal(t,
		"{{ (_keepalived_dep_check_containers if _keepalived_pod_dependencies | length > 0 else []) + [_keepalived_wait_for_ip_container] }}",
		normalizeWS(initContainersExpr),
	)

	containers, ok := podSpec["containers"].([]interface{})
	require.True(t, ok)
	require.Len(t, containers, 1)
	mainContainer := containers[0].(map[string]interface{})
	assert.Equal(t, "keepalived", mainContainer["name"])
}
