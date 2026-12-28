# ronny-1 OS-only refresh (EMP-117)

This is the narrow volume-preserving refresh exercised on December 28, 2026.
It uses the accepted EMP-107 GPT and XFS layout on the same NVMe. The current
guest and pool inventory is specific to ronny-1. Review the serial, UUID,
domain names and disk chains before reuse. Use a fresh run ID such as
`emp117-20261228`.

## Capture

Confirm that the existing off-host recovery archive remains available, the
surviving cluster has quorum, the database primary and replicas are elsewhere,
and the routed Spot registry has no active lease or transition. Coordinate
other Spot controllers to avoid launching against this host.

Cordon ksmall-1 and klarge-1 and shut down both guests gracefully via the guest
agent. Leave clammy-ng-test stopped. Keep all guest autostart directives until
capture. On the cold host execute `bash -s -- "$run_id" < capture.sh` via the
existing pinned SSH session (the script file lives on the controller).
The script writes a private metadata archive on the existing XFS volume,
including the host identity key, current libvirt configuration, inactive
snapshot XML, storage pool configuration, authorized keys and Spot registry.
It reads the seven original disk/NVRAM files for SHA-256. Save the printed
metadata archive digest privately on the controller. No guest files are
copied. The metadata archive on the same disk is useful only while that disk
remains readable.

Disable the two guest autostart entries after capture, then halt the host.
Use Control's ROCK 5B headless command with `--storage-mode refresh`,
`--layout-profile hypervisor` and `--rock-layout` pointing to the accepted
layout receipt. The command verifies the original GPT digests and filesystem
UUID before and after rewriting only EFI and root. Never use replace or
initialize for this exercise.

## Reconcile

Verify the refreshed installation and original XFS UUID, then run
EMP-107 bridge.yml from the newly provisioned SSH pin. If the last Ansible
check stalls, use the same independent pinned management session to run
`/etc/emp107/cutover confirm` before the recovery timer expires. It requires
a new boot ID and verifies the expected addresses, gateway and VLAN
memberships. Record the manual confirmation and stop the stalled process.

Run the reconciliation helper from the controller using the new management
pin and the previously saved exact digest.

```sh
ssh -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$new_pin" root@"$management_ip" \
    bash -s -- "$run_id" "$metadata_sha256" < reconcile.sh
```

It validates the metadata and all seven cold SHA-256 digests before package
installation. It restores bind mounts, libvirt settings, pool and snapshot
definitions with guests initially inactive, and the prior SSH authorizations
and empty Spot registry. A partial run leaves private files and state for
inspection. Preserve the volume and resolve the failed step before retrying.

Compare the public key from the retained metadata against the existing
trusted host fingerprint. Also derive the public fingerprint from the
retained private key on the host and compare it. Once both match the
previous pin, install the previous key and public key at
`/etc/empire/ssh_host_ed25519_key` and its .pub path, run `sshd -t` and reload
SSH. Confirm the old management pin works before discarding the bootstrap
pin. Keep this capture private.

Start guests individually, verify their original identities, IPs and K3s
readiness, and restore the original two autostart entries. Check quorum
before a graceful host reboot. Reconfirm SSH, XFS binds, guest autostart,
bridge VLAN membership, K3s readiness, PostgreSQL and the routed Spot registry.
Uncordon the nodes, verify no unexpected pending pods, and retain the
off-host archive.

The actual EMP-117 run used the same shell logic with fixed run ID
`emp117`. The helpers take an explicit run ID and expected digest for
future controlled use. Both pass Bash syntax checks. This is a host-specific
migration procedure; the generic Armlab roles are unchanged.
