# Fresh hypervisor disk and disposable Armlab guest recreation (EMP-128)

Use this procedure for a reviewed replacement disk when the guest state is disposable. It preserves the existing Armlab cluster and avoids restoring guest disks. Retain existing off-host archives and keep the retired disk offline.

1. Before removing a host, inspect Kubernetes nodes, local PV placement, unmanaged guest data, CNPG health and streaming WAL positions, and routed Spot leases. Confirm all three embedded-etcd voting members healthy and save a matching server token and fresh verified snapshot off the target. Cordon/drain only the intended server and agent, disable guest autostart and gracefully stop both. Delete their Node objects, confirm the K3s member-removal controller removed the old etcd voter and node-password secrets, and verify surviving API and both voters. Never boot an old archived member into changed membership.
2. Use Control's enrolled Tinkerbell ROCK 5B headless lifecycle with an exact new disk serial and verified board/MAC identity. Read-only discovery precedes the authorized wipe. For reused media, wipe only the reviewed idle target using a guarded Tinkerbell action then re-probe; the standard `initialize --layout-profile hypervisor` requires blank media and performs full zero comparison. Preserve the EFI, Btrfs root and XFS data layout, verify the installed SSH pin and normal reboot. Do not use the EMP-107 archive importer (it assumes old serial and guest data) or the EMP-117 refresh path (it retains the same data partition).
3. Use the previously accepted EMP-107 `bridge.yml` and actual management/physical MACs. Keep the verified bridge0/bridge0.1 layout until the separately tracked VLAN design (EMP-119) passes its pilot. Validate timed reboot/rollback and pin the new SSH identity. Run the fresh host play against only the target and pass the accepted XFS UUID and replacement serial:

   ```sh
   ansible-playbook -i inventory/hosts.yml playbooks/prepare_fresh_hypervisor.yml \
     -u root --limit ronny-1 -e "hypervisor_target=ronny-1 hypervisor_data_uuid=$data_uuid hypervisor_nvme_serial=$disk_serial"
   ansible-playbook -i inventory/hosts.yml playbooks/provision_k8s_nodes.yml \
     -u root --limit ronny-1
   ```

   The normal VM provisioning role derives persistent MAC addresses from names. Reuse the verified Debian base image from a surviving host or fetch the configured Debian image. Check guest sizing/autostart and cloud-init; DHCP may assign new addresses to the same MACs when the guest client IDs change. Match new public keys to the trusted hypervisor guest-agent fingerprints before updating SSH trust.
4. Rejoin the fresh control server first using a surviving server and known cluster identity. Pass an additional inventory with the new guest IP if DNS caching requires it. The play requires one explicit fresh target, verifies the survivor's cluster UID and old Node/password absence, uses the survivor's exact K3s release and a protected token file, and renders a join-only configuration with no cluster-init. Check that the departed etcd member is absent before running and verify all three voting members, API and Cilium after the server is Ready.

   ```sh
   ansible-playbook -i inventory/hosts.yml playbooks/rejoin_k8s_node.yml \
     -u lane --limit ksmall-1 -e "armlab_rejoin_target=ksmall-1 armlab_join_server=ksmall-3 armlab_expected_cluster_uid=$cluster_uid"
   ansible-playbook -i inventory/hosts.yml playbooks/rejoin_k8s_node.yml \
     -u lane --limit klarge-1 -e "armlab_rejoin_target=klarge-1 armlab_join_server=ksmall-1 armlab_expected_cluster_uid=$cluster_uid"
   ```

   If join fails after writing local state, inspect the actual etcd membership and node identity before any retry. This is intentionally a fresh join path; it refuses existing K3s state. Do not use a whole-cluster create/cycle for member replacement.
5. Verify all six Ready, original cluster UID, three voting members, CNPG 3/3 and WAL lag, Cilium agents/IPAM and router VIP paths, Flux reconciliation, SMART, VM pools/autostart, management SSH, and capacity. Leave the old drive offline and retain recovery evidence. The routed Spot lease registry initializes empty only when the pre-outage registry had no active leases or network transition; coordinate future routed work and revalidate its host pin.

## December 28, 2026 acceptance

Ronny-1's replacement 256 GB NVMe passed SMART; the newly initialized hypervisor layout and management bridge passed pinned normal reboot checks. The scoped host play and two guest provisions passed. A server-only fresh join against ksmall-3 restored membership in the original etcd cluster; the subsequent agent join against ksmall-1 passed. New DHCP allocations were 172.17.20.196 (ksmall-1) and 172.17.20.178 (klarge-1). Both guests have original MACs and 3072/6000 MiB sizing. Cilium allocated 10.0.1.0/24 and 10.0.0.0/24 respectively and router VIP routing includes both new addresses. The surviving 2 GiB control-plane guests experienced their existing memory-pressure/restart behavior during reduced quorum; assess as a separate capacity item.
