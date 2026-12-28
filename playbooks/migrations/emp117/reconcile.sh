#!/bin/bash
set -euo pipefail
umask 077
[[ $# -eq 2 && $1 =~ ^emp117(-[A-Za-z0-9]+)?$ && $2 =~ ^[0-9a-f]{64}$ ]]
run_id=$1
expected=$2
[[ $EUID -eq 0 ]]
work=/run/$run_id
retained=/mnt/cheapo/.$run_id
[[ "$(hostname -s)" = ronny-1 ]]
[[ "$(tr -d '[:space:]' </sys/class/nvme/nvme0/serial)" = 511220920241000331 ]]
[[ "$(findmnt -n -M /mnt/cheapo -o UUID,FSTYPE)" = "312d95bd-17dd-42b8-82d7-67b2fc387bcd xfs" ]]
[[ "$(findmnt -n -M / -o FSTYPE)" = btrfs ]]
test ! -L "$retained"
test "$(stat -c '%a:%u' "$retained")" = 700:0
(cd "$retained" && printf '%s  metadata.tar\n' "$expected" | sha256sum -c -)
mkdir -m700 "$work"
cp "$retained"/metadata.tar "$retained"/metadata.sha256 "$work"/
cd "$work"
sha256sum -c metadata.sha256
mkdir metadata
tar xf metadata.tar -C metadata
cd metadata
mkdir config
tar xf config.tar -C config
printf 'Checking untouched cold VM data\n'
(cd /mnt/cheapo && sha256sum --strict -c "$work/metadata/data.sha256")
test ! -e /etc/libvirt/qemu/ksmall-1.xml
test ! -e /usr/sbin/policy-rc.d
printf '#!/bin/sh\nexit 101\n' > /usr/sbin/policy-rc.d
chmod 755 /usr/sbin/policy-rc.d
trap 'unlink /usr/sbin/policy-rc.d' EXIT
apt-get -q update
apt-get --no-install-recommends -y install libvirt-daemon-system libvirt-clients python3-libvirt python3-lxml libvirt-daemon-config-network qemu-system-arm qemu-utils qemu-efi-aarch64 virtinst libxml2-utils dnsmasq-base xfsprogs cockpit cockpit-machines
unlink /usr/sbin/policy-rc.d
trap - EXIT
systemctl stop libvirtd.socket libvirtd-ro.socket libvirtd-admin.socket libvirtd.service
test ! -S /run/libvirt/libvirt-sock
test "$(grep -c '^UUID=312d95bd-17dd-42b8-82d7-67b2fc387bcd /mnt/cheapo xfs ' /etc/fstab)" = 1
for relative in boot images qemu/nvram; do
    source="/mnt/cheapo/libvirt/$relative"
    dest="/var/lib/libvirt/$relative"
    test -d "$source"
    install -d "$dest"
    test -z "$(find "$dest" -mindepth 1 -maxdepth 1 -print -quit)"
    grep -Fx "$source $dest none bind,x-systemd.requires-mounts-for=/mnt/cheapo 0 0" fstab.before >> /etc/fstab
    mount "$dest"
    test "$(findmnt -n -M "$dest" -o UUID)" = 312d95bd-17dd-42b8-82d7-67b2fc387bcd
done
systemctl daemon-reload
# Same image family and current virtualization configuration, with previous
# guest/pool definitions copied while the daemon is stopped. Omit autostart
# symlinks until guest definition acceptance.
mv config/etc/libvirt/qemu/autostart config/guest-autostart
cp -a config/etc/libvirt/. /etc/libvirt/
install -d /etc/qemu/firmware
cp -a config/etc/qemu/firmware/. /etc/qemu/firmware/
cp -a config/etc/systemd/system/libvirtd.service.d /etc/systemd/system/
install -d /var/lib/libvirt/qemu/snapshot
cp -a config/var/lib/libvirt/qemu/snapshot/. /var/lib/libvirt/qemu/snapshot/
test ! -e /var/lib/empire-control
jq -e '.leases == {} and .boundary == null and .network_operation == null' config/var/lib/empire-control/routed-spot/leases.json >/dev/null
cp -a config/var/lib/empire-control /var/lib/
# Require all seeded identities to exist in the old authorization file. Preserve
# the old authorization options and additional identities.
test -z "$(comm -23 <(ssh-keygen -lf /root/.ssh/authorized_keys | awk '{print $2}'|sort -u) <(ssh-keygen -lf config/root/.ssh/authorized_keys | awk '{print $2}'|sort -u))"
cp -a config/root/.ssh/. /root/.ssh/
systemctl daemon-reload
systemctl disable xfs_healer@-.service
systemctl enable --now libvirtd.service cockpit.socket
diff -u domains.txt <(virsh list --all --name | sort)
diff -u pools.txt <(virsh pool-list --name | sort)
test -z "$(virsh list --name)"
test -z "$(virsh list --all --autostart --name)"
virsh snapshot-list clammy-ng-test
for g in clammy-ng-test ksmall-1 klarge-1; do
    old="$(python3 -c 'import xml.etree.ElementTree as E,sys; print(E.parse(sys.argv[1]).findtext("uuid"))' "$g.xml")"
    test "$(virsh domuuid "$g")" = "$old"
done
printf 'All original domain UUIDs and pools defined, inactive\n'
# Keep current seeded host key for first management session until operator
# verifies previous key against the trusted original fingerprint.
