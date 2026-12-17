# Helm chart `d4qorhhw` (directory `helm/webapp`)

Deploys the whole homework application: the Python backend (Deployment, ClusterIP Service, HPA),
the Nginx frontend (Deployment, NodePort Service, ConfigMap) and the load generator
(Deployment, ConfigMap). Every resource goes into the release namespace (`d4qorh`).

## Install / upgrade / uninstall

```sh
# from the repository root
./deploy.sh                       # helm install --create-namespace, or helm upgrade if the release exists
helm uninstall webapp -n d4qorh   # removes all chart resources; the namespace itself stays
```

The Python image (`python-homework:<tag>`) must already be available to the cluster
(for k3d: `k3d image import python-homework:1.0 -c hw`).

## Values

| Key | Default | Meaning |
|---|---|---|
| `python.image.repository` / `.tag` | `python-homework` / `1.0` | Image for the backend **and** the load generator |
| `python.replicas` | `2` | Initial backend replicas (the HPA takes over afterwards) |
| `python.service.port` | `8742` | Backend ClusterIP port (also used in the Nginx config and `BACKEND_URL`) |
| `python.resources` | 100m/500m CPU, 128Mi/256Mi | Requests and limits |
| `hpa.minReplicas` / `maxReplicas` | `2` / `5` | HPA bounds |
| `hpa.targetCPUUtilizationPercentage` | `50` | HPA CPU target |
| `nginx.image` | `nginx:1.27` | Official Nginx image |
| `nginx.replicas` | `1` | |
| `nginx.service.type` / `.nodePort` | `NodePort` / `31742` | External access |
| `nginx.resources` | 50m/250m CPU, 64Mi/128Mi | |
| `loadGenerator.replicas` | `1` | |
| `loadGenerator.resources` | 50m/200m CPU, 64Mi/128Mi | |
| `loadGenerator.config.requestInterval` | `1` | Seconds between batches |
| `loadGenerator.config.computeDuration` | `5` | `seconds` of each `/api/compute` call |
| `loadGenerator.config.concurrentRequests` | `3` | Parallel requests per batch |

The HTML page comes from `files/index.html`, which is a copy of `nginx/index.html`.
The Nginx and load-generator Deployments carry a `checksum/config` annotation, so if
`helm upgrade` changes their ConfigMap, their Pods restart and pick up the new configuration.
