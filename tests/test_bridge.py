"""Offline checks for restore and subsequent router lab creation."""

import sys
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

import yaml
from ansible.errors import AnsibleFilterError

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from playbooks.filter_plugins.router_lab import router_lab_access_ports
from playbooks.migrations.emp107.convert import convert
from playbooks.migrations.emp107.import_host import merge_authorizations


class BridgeTests(unittest.TestCase):
    def test_archive_key_options_survive_seed(self):
        original = ["restrict ssh-ed25519 AAAAA worker"]
        seed = ["ssh-ed25519 AAAAA seeded", "ssh-ed25519 BBBBB operator"]
        self.assertEqual(merge_authorizations(original, seed), original + seed[1:])

    def test_router_lab_topologies(self):
        for topology in (root / "vars/router-labs").glob("*.yml"):
            for vm in yaml.safe_load(topology.read_text()).get("router_lab_vms", []):
                with self.subTest(vm=vm["hostname"], topology=topology.name):
                    ports = router_lab_access_ports(vm, "bridge0", "bridge1004")
                    original = [vm.get("primary_bridge", "bridge0")]
                    actual = [ports["primary_bridge"]]
                    for nic, mapped in zip(vm.get("extra_nics", [{"bridge": "bridge1004"}]),
                                           ports["extra_nics"], strict=True):
                        self.assertEqual(nic.get("mac_address"), mapped.get("mac_address"))
                        original.append(nic["bridge"])
                        actual.append(mapped["bridge"])
                    for legacy, spec in zip(original, actual):
                        if legacy == "bridge0":
                            self.assertEqual(spec, "bridge0")
                        else:
                            self.assertEqual(spec, "bridge0,xpath.set=./vlan/tag/@id=" + legacy[6:])

    def test_domain_restore(self):
        xml = b"""<domain><devices>
          <interface type='bridge'><source bridge='bridge0'/></interface>
          <interface type='bridge'><source bridge='bridge1004'/><mac address='52:54:00:00:01:02'/></interface>
        </devices></domain>"""
        first, second = ET.fromstring(convert(xml)).findall("devices/interface")
        self.assertIsNone(first.find("vlan"))
        self.assertEqual(second.find("source").get("bridge"), "bridge0")
        self.assertEqual(second.find("vlan/tag").get("id"), "1004")
        self.assertEqual(second.find("mac").get("address"), "52:54:00:00:01:02")

    def test_unknown_ports_rejected(self):
        with self.assertRaises(AnsibleFilterError):
            router_lab_access_ports({"primary_bridge": "bridge77"}, "bridge0", "bridge1004")
        with self.assertRaises(ValueError):
            convert(b"<domain><devices><interface type='bridge'><source bridge='bridge77'/></interface></devices></domain>")


if __name__ == "__main__":
    unittest.main()
