package openstack_helm

import (
	"bytes"
	"fmt"
	"strings"

	"gopkg.in/yaml.v2"
	"helm.sh/helm/v3/pkg/chart"
	"helm.sh/helm/v3/pkg/chart/loader"
	"helm.sh/helm/v3/pkg/chartutil"
	"helm.sh/helm/v3/pkg/registry"

	"github.com/vexxhost/atmosphere/internal/releasemanifest"
)

type HelmValues struct {
	Pod  `yaml:"pod"`
	Conf `yaml:"conf"`
}

type PodPriorityClassConfig map[string]string
type PodRuntimeClassConfig map[string]string

type PodMount map[string]interface{}

type Pod struct {
	PriorityClass    PodPriorityClassConfig    `yaml:"priorityClassName,omitempty"`
	RuntimeClass     PodRuntimeClassConfig     `yaml:"runtimeClassName,omitempty"`
	Mounts           map[string]PodMount       `yaml:"mounts,omitempty"`
	Resources        map[string]interface{}    `yaml:"resources,omitempty"`
	Autoscaling      map[string]interface{}    `yaml:"autoscaling,omitempty"`
	AntiAffinityType PodAntiAffinityTypeConfig `yaml:"affinity.anti.type,omitempty"`
}

type PodAntiAffinityTypeConfig map[string]interface{}

type Conf struct {
	Barbican  *BarbicanConf  `yaml:"barbican,omitempty"`
	Cinder    *CinderConf    `yaml:"cinder,omitempty"`
	Designate *DesignateConf `yaml:"designate,omitempty"`
	Glance    *GlanceConf    `yaml:"glance,omitempty"`
	Heat      *HeatConf      `yaml:"heat,omitempty"`
	Ironic    *IronicConf    `yaml:"ironic,omitempty"`
	Keystone  *KeystoneConf  `yaml:"keystone,omitempty"`
	Magnum    *MagnumConf    `yaml:"magnum,omitempty"`
	Manila    *ManilaConf    `yaml:"manila,omitempty"`
	Memcached *MemcachedConf `yaml:"memcached,omitempty"`
	Neutron   *NeutronConf   `yaml:"neutron,omitempty"`
	Nova      *NovaConf      `yaml:"nova,omitempty"`
	Octavia   *OctaviaConf   `yaml:"octavia,omitempty"`
	Placement *PlacementConf `yaml:"placement,omitempty"`
	Staffeln  *StaffelnConf  `yaml:"staffeln,omitempty"`
}

func (h *HelmValues) YAML() ([]byte, error) {
	return yaml.Marshal(h)
}

func (h *HelmValues) NativeHelmValues() (chartutil.Values, error) {
	yamlData, err := h.YAML()
	if err != nil {
		return nil, err
	}

	return chartutil.ReadValues(yamlData)
}

func FromYAML(yamlData []byte) (*HelmValues, error) {
	var helmValues HelmValues
	err := yaml.Unmarshal(yamlData, &helmValues)
	if err != nil {
		return nil, err
	}

	return &helmValues, nil
}

func FromYAMLString(yamlString string) (*HelmValues, error) {
	return FromYAML([]byte(yamlString))
}

func loadChart(name string) (*chart.Chart, error) {
	if !strings.HasPrefix(name, "oci://") {
		return loader.Load(name)
	}

	client, err := registry.NewClient()
	if err != nil {
		return nil, err
	}

	result, err := client.Pull(strings.TrimPrefix(name, "oci://"))
	if err != nil {
		return nil, err
	}

	return loader.LoadArchive(bytes.NewReader(result.Chart.Data))
}

func CoalescedHelmValuesFromImage(imageKey string, values *HelmValues) (*HelmValues, error) {
	src, err := releasemanifest.LoadSource("../../roles/defaults/vars/main.yml", "../../roles/defaults/defaults/main.yml")
	if err != nil {
		return nil, err
	}

	raw, ok := src.Images[imageKey]
	if !ok {
		return nil, fmt.Errorf("image %q not found in roles/defaults/vars/main.yml", imageKey)
	}

	ref, err := releasemanifest.ParseReference(raw)
	if err != nil {
		return nil, err
	}

	return CoalescedHelmValues("oci://"+ref.String(), values)
}

func CoalescedHelmValues(name string, values *HelmValues) (*HelmValues, error) {
	c, err := loadChart(name)
	if err != nil {
		return nil, err
	}

	releaseValues, err := values.NativeHelmValues()
	if err != nil {
		return nil, err
	}

	mergedValues, err := chartutil.CoalesceValues(c, releaseValues)
	if err != nil {
		return nil, err
	}

	yamlData, err := mergedValues.YAML()
	if err != nil {
		return nil, err
	}

	return FromYAMLString(yamlData)
}
