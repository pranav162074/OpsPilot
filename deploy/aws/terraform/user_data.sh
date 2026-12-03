#!/bin/bash
# First boot of the OpsPilot machine (Amazon Linux 2023): k3s and the few tools deploy.sh
# uses. Everything else arrives with each release bundle, so changing how OpsPilot is
# deployed never needs a new machine.
set -euo pipefail
exec > >(tee -a /var/log/opspilot-bootstrap.log) 2>&1

# python3.11 for deploy/smoke.py (the system python3 is 3.9); the AWS CLI is preinstalled
dnf install -y --setopt=install_weak_deps=False python3.11 tar jq

# k3s, on the Kubernetes minor version CI validates the manifests against. Traefik (the
# ingress), metrics-server (the autoscalers) and kube-router's NetworkPolicy enforcement
# all come with it. The kubeconfig is root's only.
curl -sfL https://get.k3s.io |
  INSTALL_K3S_CHANNEL=v1.34 INSTALL_K3S_EXEC="server --write-kubeconfig-mode 0600" sh -

mkdir -p /opt/opspilot/releases

# ECR login tokens last 12 hours: refreshed every 6, so a pod rescheduled at night can still
# pull its image. The script arrives with the first release (and the timer just fails
# quietly until then)
cat > /etc/systemd/system/opspilot-ecr-login.service <<'UNIT'
[Unit]
Description=Refresh OpsPilot's ECR pull secret
[Service]
Type=oneshot
ExecStart=/opt/opspilot/current/deploy/aws/instance/deploy.sh --ecr-login-only
UNIT
cat > /etc/systemd/system/opspilot-ecr-login.timer <<'UNIT'
[Unit]
Description=Refresh OpsPilot's ECR pull secret every 6 hours
[Timer]
OnBootSec=5min
OnUnitActiveSec=6h
[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable --now opspilot-ecr-login.timer

echo "OpsPilot machine ready"
