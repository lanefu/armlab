"""One-time cold import after the EMP-107 archive receiver has verified the data."""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import xml.etree.ElementTree as ET

DATA = Path("/mnt/cheapo")
STAGE = DATA / ".emp107"
META = STAGE / "metadata"
PERSISTENT = DATA / "libvirt"
SERIALS = {"ronny-1": "511220920241000331", "ronny-2": "FXS500Pro242160169"}
VIRSH = ("virsh", "-c", "qemu:///system")
BIND_PATHS = ("boot", "images", "qemu/nvram")


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def virsh(*args):
    return run(*VIRSH, *args)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fstab_fields():
    return [line.split() for line in Path("/etc/fstab").read_text().splitlines()
            if line.strip() and not line.lstrip().startswith("#")]


def preflight(host, uuid, manifest, verify_files):
    require(os.getuid() == 0 and host == socket.gethostname().split(".")[0], "Wrong host")
    require(host in SERIALS and Path("/sys/class/nvme/nvme0/serial").read_text().strip() == SERIALS[host],
            "Wrong NVMe device")
    fields = run("findmnt", "-n", "-o", "FSTYPE,UUID,FSROOT,SOURCE", "-M", str(DATA)).split()
    require(fields[:3] == ["xfs", uuid, "/"] and run("lsblk", "-no", "PKNAME", fields[3]) == "nvme0n1",
            "Wrong VM data filesystem")
    mounts = [f for f in fstab_fields() if len(f) >= 4 and f[1] == str(DATA)]
    require(len(mounts) == 1 and mounts[0][0] == "UUID=" + uuid and mounts[0][2] == "xfs"
            and "noauto" not in mounts[0][3].split(","), "Persistent UUID mount missing")
    require(STAGE.stat().st_uid == 0 and STAGE.stat().st_mode & 0o077 == 0, "Unsafe archive stage")
    require(not PERSISTENT.exists(), "Import already attempted; inspect before continuing")
    require(digest(STAGE / "SHA256SUMS") == manifest, "Manifest does not match private receipt")
    for line in (STAGE / "SHA256SUMS").read_text().splitlines() if verify_files else []:
        expected, relative = line.split("  ", 1)
        relative = Path(relative)
        require(not relative.is_absolute() and ".." not in relative.parts, "Invalid manifest path")
        # The receiver moved only the historical /mnt/cheapo children.
        path = DATA / relative.relative_to("mnt/cheapo") if relative.is_relative_to("mnt/cheapo") else STAGE / relative
        require(path.is_file() and digest(path) == expected, "Archive file mismatch: " + str(relative))
    profile = json.loads((META / "profile.json").read_text())
    require(profile["serial"] == SERIALS[host], "Unexpected archive profile identity")
    require(run("bridge", "vlan", "show", "dev", "bridge0") and
            Path("/sys/class/net/bridge0/bridge/vlan_filtering").read_text().strip() == "1",
            "Complete bridge cutover first")
    require(Path("/dev/kvm").exists(), "KVM unavailable")
    release = Path("/etc/os-release").read_text()
    require('VERSION_CODENAME=sid' in release or re.search(r'^PRETTY_NAME="lanefu [^"]+ sid"$', release, re.M),
            "Expected the audited Sid image")
    # Native pwm-fan must be attached to at least one enabled thermal zone.
    # The archived vendor binary hardcodes a hwmon index and disables kernel thermal policy.
    fans = {p.parent.resolve() for p in Path("/sys/class/thermal").glob("cooling_device*/type")
            if p.read_text().strip() == "pwm-fan" and int((p.parent / "max_state").read_text()) > 0}
    require(any(link.resolve() in fans for zone in Path("/sys/class/thermal").glob("thermal_zone*")
                if (not (zone / "mode").exists() or (zone / "mode").read_text().strip() == "enabled")
                and (zone / "policy").read_text().strip() != "user_space"
                for link in zone.glob("cdev[0-9]*")), "No enabled kernel thermal zone mapped to pwm-fan; inspect board cooling")
    return profile


def bind_storage():
    require(not any(f[1] in ["/var/lib/libvirt/" + p for p in BIND_PATHS] for f in fstab_fields()
                    if len(f) >= 2), "Existing libvirt bind entry")
    PERSISTENT.mkdir()
    PERSISTENT.chmod(0o755)
    for relative in BIND_PATHS:
        origin = STAGE / "var/lib/libvirt" / relative
        target = PERSISTENT / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.parent.chmod(0o755)
        # Archive stage and durable paths are on the same XFS filesystem.
        # Move the verified bytes without allocating a second copy.
        origin.rename(target)
        if relative == "qemu/nvram":
            run("chown", "-R", "libvirt-qemu:", str(target))
        live = Path("/var/lib/libvirt") / relative
        live.mkdir(parents=True, exist_ok=True)
        require(live.is_dir() and not any(live.iterdir()), "Live libvirt directory is not empty")
    # Keep the exact historical firmware for restored domains; package firmware remains
    # available for new guests. Preserve its internal relative symlinks.
    run("cp", "-a", str(STAGE / "usr/share/AAVMF"), str(PERSISTENT / "firmware"))
    with Path("/etc/fstab").open("a") as f:
        f.write("\n# EMP-107 persistent libvirt state\n")
        for relative in BIND_PATHS:
            f.write(f"{PERSISTENT / relative} /var/lib/libvirt/{relative} none bind,x-systemd.requires-mounts-for={DATA} 0 0\n")
    for relative in BIND_PATHS:
        run("mount", "/var/lib/libvirt/" + relative)
    dropin = Path("/etc/systemd/system/libvirtd.service.d")
    dropin.mkdir(exist_ok=True)
    (dropin / "emp107-storage.conf").write_text("[Unit]\nRequiresMountsFor=/mnt/cheapo /var/lib/libvirt/boot /var/lib/libvirt/images /var/lib/libvirt/qemu/nvram\n")
    run("systemctl", "daemon-reload")


def convert_domain(xml):
    from convert import convert
    domain = ET.fromstring(convert(xml))
    require(domain.findtext("os/type") == "hvm" and domain.find("os/type").get("machine") == "virt-10.0",
            "Unexpected domain machine type")
    for node, attribute in [(domain.find("os/loader"), None), (domain.find("os/nvram"), "template")]:
        original = node.text if attribute is None else node.get(attribute)
        path = PERSISTENT / "firmware" / Path(original).name
        require(path.is_file() and path.stat().st_size == 64 * 2**20, "Archived firmware missing")
        if attribute is None:
            node.text = str(path)
        else:
            node.set(attribute, str(path))
    return domain


def write_xml(path, root):
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def register_firmware():
    # Keep firmware="efi" and its enrolled-key and Secure Boot constraints.
    # Libvirt also matches explicit pflash paths against QEMU descriptors.
    # Sort after the distribution descriptors so new domains prefer Sid.
    directory = Path("/etc/qemu/firmware")
    directory.mkdir(parents=True, exist_ok=True)
    directory.chmod(0o755)
    for name in ("40-edk2-aarch64-secure-enrolled.json", "50-edk2-aarch64-secure.json",
                 "60-edk2-aarch64.json"):
        spec = json.loads((Path("/usr/share/qemu/firmware") / name).read_text())
        for role in ("executable", "nvram-template"):
            item = spec["mapping"][role]
            original = Path(item["filename"])
            require(original.parent == Path("/usr/share/AAVMF") and item["format"] == "raw",
                    "Review changed distribution firmware mapping")
            archived = PERSISTENT / "firmware" / original.name
            require(archived.resolve().parent == PERSISTENT / "firmware"
                    and archived.stat().st_size == 64 * 2**20, "Unexpected archived firmware")
            item["filename"] = str(archived)
        spec["description"] += " (EMP-107 archived)"
        destination = directory / ("99-emp107-" + name)
        with destination.open("x") as output:
            json.dump(spec, output, indent=2)
        destination.chmod(0o644)


def import_guests(profile):
    require("virt-10.0" in run("qemu-system-aarch64", "-machine", "help"), "QEMU lacks historical machine type")
    version = virsh("version", "--daemon")
    match = re.search(r"Running against daemon: (\d+)\.", version)
    require(match and int(match.group(1)) >= 11, "libvirt lacks Linux bridge VLAN support")
    require(not virsh("list", "--all", "--name"), "Unexpected existing domain")
    # Debian creates default pool/network on some installations. Remove only
    # its empty definitions before applying archived identities and states.
    for kind in ("pool", "net"):
        require(set(virsh(kind + "-list", "--all", "--name").splitlines()) <= {"default"},
                "Unexpected pre-existing " + kind)
        if "default" in virsh(kind + "-list", "--name").splitlines():
            virsh(kind + "-destroy", "default")
        if "default" in virsh(kind + "-list", "--all", "--name").splitlines():
            virsh(kind + "-undefine", "default")

    prepared = STAGE / "prepared"
    prepared.mkdir(mode=0o700)
    for name, chain in profile["disks"].items():
        for path in chain:
            run("qemu-img", "check", "-q", path)
            run("chown", "libvirt-qemu:", path)
        require([entry["filename"] for entry in json.loads(run("qemu-img", "info", "--output=json",
                                                            "--backing-chain", chain[0]))] == chain,
                "Unexpected restored backing chain")
        domain = convert_domain((META / (name + ".xml")).read_bytes())
        require(domain.findtext("uuid") == profile["domains"][name], "Domain UUID mismatch")
        destination = prepared / (name + ".xml")
        write_xml(destination, domain)
        run("virt-xml-validate", str(destination), "domain")

    network = META / "network-default.xml"
    virsh("net-define", str(network))
    virsh("net-autostart", "--disable", "default")
    for name in profile["pools"]:
        virsh("pool-define", str(META / ("pool-" + name + ".xml")))
        virsh("pool-start", name)
        virsh("pool-autostart", name)
    define_guests(profile)


def define_guests(profile):
    prepared = STAGE / "prepared"
    for name, expected in profile["domains"].items():
        virsh("define", "--validate", str(prepared / (name + ".xml")))
        require(virsh("domuuid", name) == expected, "Defined UUID changed")
    if "clammy-ng-test" in profile["domains"]:
        snapshot = ET.parse(META / "base.xml").getroot()
        old_domain = snapshot.find("domain")
        index = list(snapshot).index(old_domain)
        snapshot.remove(old_domain)
        snapshot.insert(index, convert_domain(ET.tostring(old_domain)))
        destination = prepared / "base.xml"
        write_xml(destination, snapshot)
        run("virt-xml-validate", str(destination), "domainsnapshot")
        virsh("snapshot-create", "clammy-ng-test", str(destination), "--redefine", "--current")
    require(not virsh("list", "--name"), "Unexpected running guest")
    require(set(virsh("pool-list", "--name").splitlines()) == set(profile["pools"]), "Pool state mismatch")
    require(not virsh("net-list", "--name"), "Unexpected active network")
    require(not virsh("list", "--all", "--autostart", "--name"), "Premature domain autostart")
    # Keep autostart disabled until the operator validates all cold definitions.
    (prepared / "ready").write_text("Definitions imported; safe to start reviewed guests one at a time.\n")


def import_host(host, profile):
    # Keep Debian package-created daemon stopped until persistent paths are mounted.
    require(not Path("/run/libvirt/libvirt-sock").exists(), "Libvirt socket exists; inspect before import")
    bind_storage()
    register_firmware()
    run("systemctl", "enable", "--now", "libvirtd.service")
    import_guests(profile)
    restore_automation(host)


def merge_authorizations(previous, seeded):
    # Retain original options. A bare duplicate of a restricted key would
    # grant the unrestricted login before SSH checks the restricted line.
    entries = previous.copy()
    existing = {word for line in previous if not line.lstrip().startswith("#")
                for word in line.split()}
    for line in seeded:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        fields = line.split()
        require(len(fields) >= 2 and fields[0] in ("ssh-ed25519", "ssh-rsa"),
                "Review unexpected seed key format")
        if fields[1] not in existing:
            entries.append(line)
            existing.add(fields[1])
    return entries


def restore_automation(host):
    if host == "ronny-1":
        registry = STAGE / "var/lib/empire-control/routed-spot"
        state = json.loads((registry / "leases.json").read_text())
        require(state["version"] == 1 and state["leases"] == {} and not state["boundary"]
                and not state.get("network_operation"), "Archived routed Spot registry busy")
        destination = Path("/var/lib/empire-control")
        require(not destination.exists(), "Existing routed Spot registry")
        run("cp", "-a", str(registry.parent), str(destination))
    # Preserve old operator authorization as well as the new provisioned keys.
    keys = Path("/root/.ssh/authorized_keys")
    previous = (STAGE / "root/.ssh/authorized_keys").read_text().splitlines()
    current = keys.read_text().splitlines()
    keys.write_text("\n".join(merge_authorizations(previous, current)) + "\n")
    keys.chmod(0o600)
    known_hosts = Path("/root/.ssh/known_hosts")
    if not known_hosts.exists() and (STAGE / "root/.ssh/known_hosts").is_file():
        run("cp", "-a", str(STAGE / "root/.ssh/known_hosts"), str(known_hosts))
    run("systemctl", "enable", "--now", "cockpit.socket")


if __name__ == "__main__":
    os.umask(0o077)
    action, host, uuid, manifest = sys.argv[1:]
    require(action in ("check", "import"), "Unknown action")
    profile = preflight(host, uuid, manifest, verify_files=action == "import")
    if action == "import":
        import_host(host, profile)
