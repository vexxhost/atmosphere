# `neutron`

When OVN TLS is enabled, the OVN VPN agent mounts the `ovn-controller-tls`
Secret at `/etc/neutron/ovn-certs` for its Southbound OVSDB connection. The
Neutron role supplies the mount through `pod.mounts.ovn_vpn_agent.ovn_vpn_agent`.
