# Hypervisor bridge cutover

Use this once per fresh install, before importing any guests. The original
NetworkManager hosts are outside this play's scope. Verify the direct DHCP
seed survives reboot with systemd-networkd enabled and NetworkManager
disabled. Use a stable physical MAC, a separate management MAC copied from
the old bridge, and an expected DHCP lease for each. Verify the switch port
has native VLAN 20 and tagged VLANs 1001, 1004 and 1005. Keep the PXE path
in local-boot mode throughout both boots.

From the repo root, activate the Ansible environment and use the controller
SSH agent with root access. Verify the seed SSH host key first. The play
needs Python 3, iproute2 and ping on the host. Supply the private inputs
in a local file outside Git with keys `bootstrap_ip`, `uplink_mac`,
`management_ip` and `management_mac` (lowercase MACs). The hostname must
match the inventory name.

```sh
ANSIBLE_HOST_KEY_CHECKING=True ansible-playbook playbooks/migrations/emp107/bridge.yml \
  -i inventory/hosts.yml -u root --limit "$host" -e "@$private_inputs"
```

The play arms a 180-second local recovery timer, creates a filtering bridge
before attaching the uplink and tries the networkd files in /run. Their
01 prefix takes precedence over the generated netplan networkd seed.
Networkd creates bridge0 and bridge0.1 before
the uplink is attached. Creating the bridge separately with ip link can
leave networkd unable to attach ports after a File exists error.
The controller opens independent SSH connections pinned to the original
Ed25519 host key. A successful check of the address, route, gateway and
exact VLAN memberships allows persistence and reboot. The timer starts
again on boot and is disarmed only after the controller verifies a new
boot ID and working bridge. Inspect `systemctl status emp107-rescue.timer`
and `bridge vlan show` after cutover.

If verification fails, wait for the timer to remove the staged persistent
files and reboot into the original seed. Recheck both DHCP leases before
using PoE. Review `journalctl -b -1 -u emp107-stage -u emp107-rescue`.
The timer cannot recover firmware failure or a boot that never reaches
systemd. For a retry first verify the direct DHCP path, no remaining
01-armlab files, and an inactive, disabled timer. Archive /etc/emp107 and
both /etc/systemd/system/emp107-rescue.* units outside those paths, then
run `systemctl daemon-reload`.

## Guest access ports

The bridge's internal default VLAN 1 maps to **untagged** frames on the
uplink. The switch classifies these frames as VLAN 20. Only bridge0.1
has a management address. The bridge self port has no access to lab VLANs.
Keep the default PVID at 1 because libvirt removes VLAN 1 when assigning
a tap to a different VLAN. See [Linux bridge VLAN handling](https://github.com/libvirt/libvirt/blob/master/src/util/virnetdevbridge.c)
and [guest VLAN support](https://libvirt.org/formatdomain.html#setting-vlan-tag-on-supported-network-types).

Verify `virsh -c qemu:///system version --daemon` reports libvirt 11 or
later. For each archived inactive XML file, prepare and inspect a separate
copy before defining it. Preserve the original through both migrations.

```sh
python3 playbooks/migrations/emp107/convert.py "$original" "$prepared"
virt-xml-validate "$prepared" domain
```

Ordinary bridge0 NICs stay unchanged. Former bridge1001/1004/1005 NICs
become individual access ports on bridge0, each with one libvirt VLAN tag.
The router lab play translates legacy topology names to virt-install
network arguments on filtering hosts. VLAN 1002 is guest-local only.
Keep the generic collection and other hosts' bridge-per-VLAN inputs intact.

Check `virsh domiflist` and `bridge vlan show` after each start. Each tap
must have exactly one PVID marked Egress Untagged, with no VLAN 1 on lab
taps. Verify guest DHCP and management, BGP and guest-to-guest reachability
on intended networks, and isolation between VLANs. Check the controller
and worker checkouts include the updated router provisioning play before
resuming routed jobs. Run `python tests/test_bridge.py` for offline tests.

## Cold VM restore

Run the Control archive receiver first. Verify the installed root is Sid,
the data UUID matches the Tinkerbell receipt, and the bridge cutover is
confirmed on a new boot. Use the management address and its verified SSH
key. The archive manifest digest must come from the earlier independently
verified NAS backup. Pass it and the data UUID privately:

```sh
ansible-playbook playbooks/migrations/emp107/import.yml \
  -i inventory/hosts.yml -u root --limit "$host" \
  -e "data_uuid=$data_uuid manifest_sha256=$manifest_sha256"
```

The import rechecks every archived regular file (including relocated data),
the old host NVMe serial, the UUID-mounted XFS filesystem and its fstab
entry. It also requires /dev/kvm and a kernel-managed pwm-fan cooling device
attached to an enabled thermal zone. The old vendor fan-control executable
assumes specific sysfs paths and disables native thermal control. Review
the new driver's cooling states and temperatures under load before
accepting guest operation. If the kernel lacks a functioning cooling
device, finish board cooling first. Keep the archived source and binary
available privately.

The play installs current Sid QEMU/libvirt and Cockpit, verifies QEMU
machine compatibility and libvirt VLAN support, and creates persistent
bind mounts for the original libvirt boot, image and NVRAM paths. These
mounts require the data filesystem and libvirtd requires them. It retains
the archived firmware under the persistent data filesystem for the old
VMs, so package upgrades can independently maintain current firmware for
new guests. On Sid, explicit pflash paths must match the QEMU descriptors
when XML requests automatic EFI selection. The importer registers low-priority
99-emp107 descriptors under /etc/qemu/firmware using the archived paths,
preserving Secure Boot and enrolled-key constraints. Retain those descriptors
or regenerate them on an OS refresh. It validates the cold QCOW2 chains and inactive domain XML,
recreates pool UUIDs and the inactive default network, and redefines the
clammy-ng-test external snapshot using converted embedded domain XML.
The original and prepared XML remain in the root-only private stage.
On ronny-1 it restores the empty routed Spot registry. Both hosts keep
seed SSH authorization and previous authorized keys.

A partially failed import leaves its staging and definitions for
inspection. Keep the VM data filesystem and off-host archive intact.
Review existing bind mounts, fstab, daemon state and any partial definitions
before retrying. For a later planned OS refresh, keep the data partition
and these persistent paths and record fresh cold definitions and hashes,
then apply only the required package, mount and metadata reconciliation.
The one-time importer expects a fresh OS and an unused persistent
libvirt directory.

Package-default NFS and Samba had no custom exports on either source
host, Podman had no containers, and neither had libvirt hooks. The staged
old host files remain available for selective recovery. Do not copy
NetworkManager, vendor thermal services, fstab, or other old system
configuration over the confirmed Sid configuration. The new SSH host
keys are the provisioned identity verified by the bridge cutover. Review
the archive's old host key fingerprints and any client pins privately,
updating trust deliberately where needed.

### Start and acceptance

The importer leaves every guest off with no domain autostart, including
clammy-ng-test. Review the archived autostart list and each prepared XML
as root, then start guests one at a time in the order selected for the
Armlab recovery. After confirming each guest, restore its historical
autostart:

```sh
virsh start "$guest"
# Verify guest DHCP, network and application readiness from the controller.
grep -Fx "$guest" /mnt/cheapo/.emp107/metadata/autostart.txt
virsh autostart "$guest"
```

Leave clammy-ng-test off and non-autostart. Verify `virsh list --all`,
`virsh list --all --autostart`, pool list, network state, original MACs,
and `virsh snapshot-current clammy-ng-test --name` on ronny-1. Reboot
with the same local-boot provisioning reservation after application
recovery, check all persistent mounts, and confirm historical autostart
and thermal behavior. Run the bridge guest checks above, then validate
the controller's routed Spot registry and a controlled routed lab
lifecycle on ronny-1 before resuming production Spot work.
