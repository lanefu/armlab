#!/bin/bash
set -e

CONTROL_NODE="ksmall-1"
VIP=172.17.20.40
INTERFACE=enp1s0
NGINX_VIP=172.17.20.41
FLUX_CONFIG=armlab_flux.conf
export ANSIBLE_INVENTORY=inventory/hosts.yml
export VIP INTERFACE

# A retired cluster has no bootstrap target until its next inventory is configured.
control_hosts=$(ansible "k3s_nodes:&${CONTROL_NODE}" --list-hosts)
if ! grep -Fxq "    ${CONTROL_NODE}" <<< "${control_hosts}"; then
  echo "Armlab has no configured bootstrap control node (${CONTROL_NODE}); configure the K3s inventory first." >&2
  exit 1
fi

echo forget about all those old hosts
for host in ksmall-1 ksmall-2 ksmall-3 kmedium-1 kmedium-2 kmedium-3; do
  ssh-keygen -R ${host}
done

ansible-playbook playbooks/provision_k8s_nodes.yml -e @vars/local.yml -u root
ansible-playbook playbooks/ping_k8s_nodes.yml -i inventory/hosts.yml
#ansible-playbook playbooks/update_k8s_nodes.yml --become

ansible-playbook playbooks/provision_k8s_cluster.yml --become
echo fetching kubeconfig
./scripts/fetch_kubeconfig.sh ${CONTROL_NODE}
export KUBECONFIG="$(pwd)/kubeconfig"

kubectl get nodes

./scripts/install_kube-vip_arp.sh
echo switching KUBECONFIG to VIP before cilium
./scripts/fetch_kubeconfig.sh ${CONTROL_NODE} ${VIP}
cilium install --version v1.20.0 --set clustermesh.mcsapi.enabled=false \
  --set ipam.mode=cluster-pool \
  --set ipam.operator.clusterPoolIPv4PodCIDRList="{10.0.0.0/8}" \
  --set ipam.operator.clusterPoolIPv4MaskSize=24

kubectl -n kube-system get pods

kubectl apply -f https://raw.githubusercontent.com/inlets/inlets-operator/master/contrib/nginx-sample-deployment.yaml -n default
kubectl expose deployment nginx-1 --port=80 --type=LoadBalancer -n default --load-balancer-ip=${NGINX_VIP}

./scripts/install_traefik_with_kube-vip.sh
./scripts/bootstrap_flux.sh ${FLUX_CONFIG}

./scripts/install_metallb.sh

kubectl get services --all-namespaces

n=0
until [ "$n" -ge 15 ]; do
  curl 'http://echo.ktest.angrybear.com' | jq '.request.headers' && break
  n=$((n + 1))
  sleep 2
  echo "try ${n}: retrying echo server test"
done
