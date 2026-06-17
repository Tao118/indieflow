#!/bin/bash
set -e
echo "Deploying CreatorFlow to Kubernetes..."
kubectl apply -f infra/k8s/namespace.yaml
kubectl apply -f infra/k8s/configmap.yaml
kubectl apply -f infra/k8s/secret.yaml
kubectl apply -f infra/k8s/postgres.yaml
kubectl apply -f infra/k8s/redis.yaml
kubectl apply -f infra/k8s/milvus.yaml
kubectl apply -f infra/k8s/backend.yaml
kubectl apply -f infra/k8s/frontend.yaml
kubectl apply -f infra/k8s/celery-worker.yaml
kubectl apply -f infra/k8s/ingress.yaml
kubectl apply -f infra/k8s/monitoring.yaml
echo "Deployment complete. Waiting for pods..."
kubectl get pods -n creatorflow -w
