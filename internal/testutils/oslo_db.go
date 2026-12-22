package testutils

import (
	"strings"
	"testing"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"

	"github.com/vexxhost/atmosphere/internal/openstack_helm"
)

func TestDatabaseConf(t *testing.T, config *openstack_helm.DatabaseConf) {
	assert.Equal(t, 600, config.ConnectionRecycleTime)
	assert.Equal(t, 5, config.MaxPoolSize)
	assert.Equal(t, -1, config.MaxRetries)
}

func podNameForClass(pod string) string {
	// There are a few pods which are built/created inside "helm-toolkit" so
	// we cannot refer to them by their full name or the code will get real
	// messy.
	if strings.HasSuffix(pod, "db_init") {
		return "db_init"
	} else if strings.HasSuffix(pod, "db_sync") {
		return "db_sync"
	} else if strings.HasSuffix(pod, "_bootstrap") {
		return "bootstrap"
	}

	return pod
}

func TestAllPodsHaveRuntimeClass(t *testing.T, vals *openstack_helm.HelmValues) {
	for pod := range vals.Pod.Mounts {
		podName := podNameForClass(pod)
		assert.Contains(t, vals.Pod.RuntimeClass, podName)
	}
}

func TestAllPodsHavePriorityClass(t *testing.T, vals *openstack_helm.HelmValues) {
	for pod := range vals.Pod.Mounts {
		podName := podNameForClass(pod)
		assert.Contains(t, vals.Pod.PriorityClass, podName)
	}
}

func TestAllPodsHaveAntiAffinityType(t *testing.T, vals *openstack_helm.HelmValues) {
	for pod := range vals.Pod.AntiAffinityType {
		podName := podNameForClass(pod)

		expected := "requiredDuringSchedulingIgnoredDuringExecution"

		defaultRaw, ok := vals.Pod.AntiAffinityType["default"]
		require.True(t, ok, "default key not found in affinity.anti.type block")

		actual, ok := defaultRaw.(string)
		require.True(t, ok, "default anti affinity type is not a string")

		assert.Equal(t, expected, actual, "anti affinity type does not match expected value")
		assert.Contains(t, vals.Pod.AntiAffinityType, podName)
	}
}

func asStringMap(v interface{}) (map[string]interface{}, bool) {
	switch m := v.(type) {
	case map[string]interface{}:
		return m, true
	case map[interface{}]interface{}:
		out := make(map[string]interface{}, len(m))
		for k, val := range m {
			if ks, ok := k.(string); ok {
				out[ks] = val
			}
		}
		return out, true
	default:
		return nil, false
	}
}

func checkResourceTree(t *testing.T, prefix string, tree map[string]interface{}, checked *int) {
	t.Helper()
	for k, v := range tree {
		if k == "enabled" || k == "jobs" {
			continue
		}
		m, ok := asStringMap(v)
		if !ok {
			continue
		}
		path := prefix + "." + k
		if reqRaw, hasReq := m["requests"]; hasReq {
			*checked++
			req, ok := asStringMap(reqRaw)
			require.True(t, ok, "%s.requests must be a map", path)
			assert.NotEmpty(t, req["cpu"], "%s.requests.cpu must be set", path)
			assert.NotEmpty(t, req["memory"], "%s.requests.memory must be set", path)

			limRaw, hasLim := m["limits"]
			require.True(t, hasLim, "%s.limits must be set", path)
			lim, ok := asStringMap(limRaw)
			require.True(t, ok, "%s.limits must be a map", path)
			assert.NotEmpty(t, lim["memory"], "%s.limits.memory must be set", path)
			_, hasCPU := lim["cpu"]
			assert.False(t, hasCPU, "%s.limits must not contain a cpu key (neither value nor null)", path)
		} else {
			checkResourceTree(t, path, m, checked)
		}
	}
}

func TestAllPodsHaveResources(t *testing.T, vals *openstack_helm.HelmValues) {
	require.NotNil(t, vals.Pod.Resources, "pod.resources must be configured")
	enabled, ok := vals.Pod.Resources["enabled"].(bool)
	require.True(t, ok && enabled, "pod.resources.enabled must be true")

	checked := 0
	checkResourceTree(t, "pod.resources", vals.Pod.Resources, &checked)
	require.Greater(t, checked, 0, "expected at least one component under pod.resources")
}
