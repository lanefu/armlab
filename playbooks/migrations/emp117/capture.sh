#!/bin/bash
# Capture only metadata and cold VM digests on the retained XFS filesystem.
set -euo pipefail
[[ $# -eq 1 && $1 =~ ^emp117(-[A-Za-z0-9]+)?$ ]]
run_id=$1
[[ $EUID -eq 0 ]]
work=/run/$run_id
retained=/mnt/cheapo/.$run_id
test "$(hostname -s)" = ronny-1
[[ "$(tr -d '[:space:]' </sys/class/nvme/nvme0/serial)" = 511220920241000331 ]]
test "$(findmnt -no UUID /mnt/cheapo)" = 312d95bd-17dd-42b8-82d7-67b2fc387bcd
test -z "$(virsh list --name)"
test "$(virsh list --all --name | sed '/^$/d' | sort | paste -sd, -)" = clammy-ng-test,klarge-1,ksmall-1
test "$(virsh list --all --autostart --name | sed '/^$/d' | sort | paste -sd, -)" = klarge-1,ksmall-1
exec 9<>/var/lib/empire-control/routed-spot/lock
flock -n 9
jq -e ".leases == {} and .boundary == null and .network_operation == null" /var/lib/empire-control/routed-spot/leases.json >/dev/null
umask 077
mkdir -m700 "$work"
cd "$work"
virsh list --all --autostart --name | sort > autostart.txt
virsh pool-list --all --name | sort > pools.txt
virsh list --all --name | sort > domains.txt
for d in ksmall-1 klarge-1 clammy-ng-test; do virsh dumpxml --inactive "$d" > "$d.xml"; done
virsh snapshot-dumpxml clammy-ng-test base > base.xml
cp /etc/fstab fstab.before
cd /
tar --numeric-owner --acls --xattrs -cf "$work/config.tar" etc/empire etc/libvirt etc/qemu/firmware etc/systemd/system/libvirtd.service.d root/.ssh var/lib/empire-control var/lib/libvirt/qemu/snapshot etc/ssh/sshd_config.d
cd /mnt/cheapo
sha256sum machines/ktest/ksmall-1.img.qcow2 machines/ktest/klarge-1.img.qcow2 libvirt/images/clammy-ng-test.base libvirt/images/clammy-ng-test.qcow2 libvirt/qemu/nvram/*_VARS.fd > "$work/data.sha256"
cd "$work"
tar -cf "$work/metadata.tar" config.tar data.sha256 autostart.txt pools.txt domains.txt ksmall-1.xml klarge-1.xml clammy-ng-test.xml base.xml fstab.before
sha256sum metadata.tar > metadata.sha256
mkdir -m700 "$retained"
cp metadata.tar metadata.sha256 "$retained/"
sync -f "$retained"
(cd "$retained" && sha256sum -c metadata.sha256)
cat metadata.sha256
date -u
