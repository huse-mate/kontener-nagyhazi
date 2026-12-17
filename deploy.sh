#!/bin/sh
# Install or upgrade the whole application with Helm.
set -e
cd "$(dirname "$0")"
NAMESPACE=d4qorh
RELEASE=webapp

if ! command -v helm >/dev/null 2>&1; then
  echo "helm is not installed" >&2
  exit 1
fi

if helm status "$RELEASE" -n "$NAMESPACE" >/dev/null 2>&1; then
  echo "Release $RELEASE exists -> upgrading"
  helm upgrade "$RELEASE" ./helm/webapp -n "$NAMESPACE"
else
  echo "Release $RELEASE not found -> installing"
  helm install "$RELEASE" ./helm/webapp -n "$NAMESPACE" --create-namespace
fi

helm status "$RELEASE" -n "$NAMESPACE"
