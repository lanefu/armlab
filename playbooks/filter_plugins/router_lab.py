"""Translate router lab network names for a VLAN-filtering Linux bridge."""

from ansible.errors import AnsibleFilterError


def access_port(bridge):
    if bridge == "bridge0":
        return bridge
    if bridge not in {"bridge1001", "bridge1002", "bridge1004", "bridge1005"}:
        raise AnsibleFilterError(f"Unknown router lab network {bridge!r}")
    # The shared role passes this directly to virt-install --network=bridge=...
    # A single libvirt VLAN tag assigns an untagged access port.
    return f"bridge0,xpath.set=./vlan/tag/@id={bridge[6:]}"


def router_lab_access_ports(vm, primary, extra):
    return dict(
        vm,
        primary_bridge=access_port(vm.get("primary_bridge", primary)),
        extra_nics=[
            dict(nic, bridge=access_port(nic["bridge"]))
            for nic in vm.get("extra_nics", [{"bridge": extra}])
        ],
    )


class FilterModule:
    def filters(self):
        return {"router_lab_access_ports": router_lab_access_ports}
