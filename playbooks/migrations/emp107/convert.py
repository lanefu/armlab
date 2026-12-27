"""Prepare new inactive libvirt XML without altering the original archive."""

import argparse
import os
from pathlib import Path
from xml.dom import minidom


def convert(xml):
    doc = minidom.parseString(xml)
    if doc.documentElement.tagName != "domain":
        raise ValueError("expected inactive domain XML")
    for nic in doc.getElementsByTagName("interface"):
        if nic.getAttribute("type") != "bridge" or nic.getElementsByTagName("vlan"):
            raise ValueError("expected a plain bridge NIC")
        source, = nic.getElementsByTagName("source")
        bridge = source.getAttribute("bridge")
        if bridge == "bridge0":
            continue
        if bridge not in {"bridge1001", "bridge1004", "bridge1005"}:
            raise ValueError(f"unexpected source bridge {bridge!r}")
        source.setAttribute("bridge", "bridge0")
        vlan = doc.createElement("vlan")
        tag = doc.createElement("tag")
        tag.setAttribute("id", bridge[6:])
        vlan.appendChild(tag)
        nic.insertBefore(vlan, source)
    return doc.toxml(encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = convert(args.original.read_bytes())
    os.umask(0o077)
    with args.output.open("xb") as output:
        output.write(data)
