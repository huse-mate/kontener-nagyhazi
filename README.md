# Kubernetes homework – two-tier web app (Nginx + Python, HPA, Helm)

Neptun code / namespace: **`d4qorh`** · Python Service port (RandomPort-1): **8742** · Nginx NodePort (RandomPort-2): **31742**

The whole thing was run on a local single-node k3s cluster (k3d, k3s v1.35 in Docker),
which includes metrics-server, so `kubectl top` and the HPA work without extra setup.
The full terminal outputs of every experiment are in [`docs/outputs/`](docs/outputs/).

## Repository layout

```
python-app/   app.py, Dockerfile, requirements.txt   (one image, two modes)
nginx/        index.html, nginx.conf                  (source of the Nginx ConfigMap)
k8s/          plain Kubernetes manifests (incl. python-hpa.yaml)
helm/webapp/  Helm chart "d4qorhhw" (Chart.yaml, values.yaml, templates/, README.md)
deploy.sh     install-or-upgrade script (Helm)
README.txt    answers to the Deployment / ReplicaSet / Service questions (7.3)
docs/         recorded terminal outputs and screenshots
```

## 1. Application overview

| Component | Kind | What it does |
|---|---|---|
| `nginx-frontend` | Deployment (1 replica), NodePort Service | Serves the HTML page and proxies `/api/*` and `/health` to the backend |
| `python-backend` | Deployment (2–5 replicas, HPA), ClusterIP Service | Flask API: `/api/message`, `/api/info`, `/api/compute?seconds=N` (max 15 s, counts primes), `/health` |
| `python-load-generator` | Deployment (1 replica) | Same image as the backend with `APP_MODE=load-generator`; sends batches of concurrent `/api/compute` requests to the backend Service |

Configuration lives in two ConfigMaps: `nginx-config` (the Nginx config and the HTML page) and `load-generator-config`.

## 2. Architecture

![Architecture diagram](docs/architecture.svg)

Nginx and the load generator reach the backend only through the Service name `python-backend`, never through Pod IPs.

## 3. Docker image creation

One image is used for both Python components. The mode is selected by the `APP_MODE` environment variable (`server`, the default, or `load-generator`).

```sh
docker build -t python-homework:1.0 python-app
# local k3d cluster: make the image available to the node
k3d image import python-homework:1.0 -c hw
```

`python:3.12-slim` is the base image. The image installs Flask and requests, copies `app.py` and exposes port 5000.
`app.py` also handles SIGTERM. Otherwise Python running as PID 1 ignores it, and every pod deletion would wait the full 30-second grace period before being killed.

For the update experiment, version 2.0 only changes `VERSION` and `MESSAGE` ([diff](docs/outputs/09-app-v2.diff)):

```sh
sed -i 's/^VERSION = "1.0"/VERSION = "2.0"/; s/^MESSAGE = .*/MESSAGE = "Hello from Python 2.0 (rolling update)!"/' python-app/app.py
docker build -t python-homework:2.0 python-app && k3d image import python-homework:2.0 -c hw
```

## 4. Kubernetes deployment (plain manifests)

```sh
kubectl create namespace d4qorh
kubectl apply -f k8s/
kubectl get all -n d4qorh
curl http://localhost:31742/          # k3d maps node port 31742 to localhost
```

Output: [`01-kubectl-deploy.txt`](docs/outputs/01-kubectl-deploy.txt). Resource summary:

| Resource | Name | Key settings |
|---|---|---|
| Deployment | python-backend | 2 replicas, image `python-homework:1.0`, port 5000, `APP_MODE=server`, readiness and liveness probes on `/health` |
| Service | python-backend | ClusterIP, port 8742 → 5000 |
| HPA | python-hpa | autoscaling/v2, python-backend, 2–5 replicas, CPU 50 % |
| Deployment | nginx-frontend | 1 replica, `nginx:1.27`, ConfigMap mounted as `conf.d/default.conf` and `html/index.html` |
| Service | nginx-frontend | NodePort 31742, port 80 → 80 |
| ConfigMap | nginx-config | `default.conf`, `index.html` |
| Deployment | python-load-generator | 1 replica, same image, `APP_MODE=load-generator`, `envFrom: load-generator-config` |
| ConfigMap | load-generator-config | `BACKEND_URL`, `REQUEST_INTERVAL`, `COMPUTE_DURATION`, `CONCURRENT_REQUESTS` |

## 5. Load generation

In `load-generator` mode the app reads four environment variables, all taken from the ConfigMap through `envFrom`:

| Variable | Meaning | Initial value |
|---|---|---|
| `BACKEND_URL` | Backend Service URL | `http://python-backend:8742` |
| `REQUEST_INTERVAL` | Pause between batches (s) | `1` |
| `COMPUTE_DURATION` | `seconds` parameter of every `/api/compute` call | `5` |
| `CONCURRENT_REQUESTS` | Parallel requests per batch (ThreadPoolExecutor) | `3` |

It runs in an endless loop: it sends `CONCURRENT_REQUESTS` requests in parallel, logs `status hostname execution_time` (or the error) for each, sleeps `REQUEST_INTERVAL` seconds and repeats.
Environment variables are only read when the container starts. So after changing the ConfigMap, I run
`kubectl rollout restart deployment/python-load-generator -n d4qorh`. In the Helm chart, a checksum annotation does this restart automatically.

Experiments (each step: `kubectl patch configmap ...`, then `rollout restart`):

| Experiment | Interval / duration / concurrency | Backend CPU (HPA target column) | Replicas | Output |
|---|---|---|---|---|
| Low | 15 s / 0.5 s / 1 | 1–15 % | 2 | [`03`](docs/outputs/03-loadgen-low.txt), [`04`](docs/outputs/04-hpa-A-min-replicas.txt) |
| Medium | 6 s / 1 s / 1 | 20–36 % (pods at 40–55m) | 2 | [`05`](docs/outputs/05-loadgen-medium.txt) |
| High | 1 s / 10 s / 10 | 400–450 % (pods at ~450m, near the 500m limit) | 2 → 4 → 5 (max) | [`10`](docs/outputs/10-hpa-B-scale-up.txt) |

Note: because the CPU request is only 100m, a single busy request (up to 500m) already means 500 % of the request on that pod. My first "medium" attempt (10 s / 2 s / 2) therefore already scaled to 5 replicas. The settings above are the ones that stay below the 50 % target.

## 6. Resource management

| Component | CPU request | CPU limit | Memory request | Memory limit |
|---|---|---|---|---|
| Python backend | 100m | 500m | 128Mi | 256Mi |
| Nginx frontend | 50m | 250m | 64Mi | 128Mi |
| Load generator | 50m | 200m | 64Mi | 128Mi |

`kubectl top pods -n d4qorh` during the high-load experiment:

```
NAME                                     CPU(cores)   MEMORY(bytes)
nginx-frontend-7f99bc5d85-9h4mp          0m           12Mi
python-backend-5cfbb68c57-68lff          446m         23Mi
python-backend-5cfbb68c57-d79qm          440m         23Mi
python-backend-5cfbb68c57-l99th          429m         22Mi
python-backend-5cfbb68c57-nmdf5          456m         22Mi
python-backend-5cfbb68c57-rvb6r          444m         22Mi
python-load-generator-5f559986ff-ds77n   2m           21Mi
```

**Questions**

1. **Request vs. limit.** The *request* is the amount the scheduler reserves for the container. A pod is only placed on a node with that much unreserved capacity, and under contention the container is guaranteed at least that share. The *limit* is the maximum the container may use.
2. **Using more CPU than the limit.** CPU is compressible, so the container is *throttled* by the CFS quota and simply runs slower. It is not killed. This is visible above: the backend pods stop at about 450–500m, never above the 500m limit.
3. **Exceeding the memory limit.** Memory is not compressible. The kernel OOM-kills the container (`OOMKilled`), and the kubelet restarts it according to `restartPolicy`.
4. **Why CPU requests matter for HPA.** HPA *Utilization* is measured as a percentage of the request (usage ÷ request). Without a CPU request the HPA can't compute utilization and won't scale (`<unknown>`). The request value also sets how sensitive the HPA is: with 100m, a pod using 50m is already at the 50 % target.
5. **Who uses the CPU under high load.** The **Python backend** pods, which do the prime calculation. The load generator (about 2m) and Nginx (about 0m) mostly wait on network I/O. The load generator sends directly to the backend Service, so Nginx isn't involved at all.

## 7. HPA

[`k8s/python-hpa.yaml`](k8s/python-hpa.yaml): `autoscaling/v2`, target Deployment `python-backend`, min 2, max 5, CPU `averageUtilization: 50`.

The HPA computes `desired = ceil(current × currentUtilization / 50 %)`, capped to [2, 5]. Utilization is the average CPU usage of the backend pods divided by their **request** (100m). So when the average pod uses more than 50m, the HPA scales up. Scale-up happens right away. Scale-down uses a default 5-minute stabilization window, so the replica count only drops after the load has been low for 5 minutes.

**Experiment A – minimum replicas** ([`04`](docs/outputs/04-hpa-A-min-replicas.txt)): with low load the HPA keeps 2 replicas.
```
NAME         REFERENCE                   TARGETS       MINPODS   MAXPODS   REPLICAS
python-hpa   Deployment/python-backend   cpu: 1%/50%   2         5         2
```

**Experiment B – scale up** ([`10`](docs/outputs/10-hpa-B-scale-up.txt)): high load (1 s / 10 s / 10), sampled every 15 s:
```
16:48:24  cpu: 20%/50%    replicas 2
16:48:39  cpu: 41%/50%    replicas 2
16:48:54  cpu: 189%/50%   replicas 2
16:49:09  cpu: 452%/50%   replicas 4
16:49:25  cpu: 440%/50%   replicas 5
 ...      (stays 300–450 %, replicas 5 for the rest of the run)
```
`kubectl describe hpa` shows that it is capped at the maximum:
```
Deployment pods:  5 current / 5 desired
ScalingLimited    True    TooManyReplicas   the desired replica count is more than the maximum replica count
```
The demand is about 10 parallel CPU-bound requests (each up to 500m), which would need far more than 5 pods at 50m each. The HPA still never goes above 5.

**Experiment C – scale down** ([`11`](docs/outputs/11-hpa-C-scale-down.txt)): load generator scaled to 0 at 16:52:05.
```
16:52:05  cpu: 387%/50%   replicas 5
16:53:05  cpu: 1%/50%     replicas 5    <- load gone, stabilization window running
 ...
16:57:36  cpu: 1%/50%     replicas 5 -> Deployment already at 2
Normal  SuccessfulRescale  New size: 2; reason: All metrics below target
$ kubectl get hpa -n d4qorh
python-hpa   Deployment/python-backend   cpu: 1%/50%   2   5   2
```

## 8. Fault tolerance

Python backend ([`06`](docs/outputs/06-fault-python.txt)), with the HPA at 5 replicas:
```
$ kubectl delete pod python-backend-5cfbb68c57-69nnk -n d4qorh --wait=false
$ kubectl get pods -n d4qorh -l app=python-backend
python-backend-5cfbb68c57-69nnk   1/1     Terminating         0          2m
python-backend-5cfbb68c57-psjvh   0/1     ContainerCreating   0          1s     <- replacement
...  (8 s later: 5/5 Running, HPA still 5 replicas)
```
During this, `/api/info` through Nginx and `/api/message` through the Service (from a temporary curl pod) both kept answering.

Nginx frontend ([`07`](docs/outputs/07-fault-nginx.txt)): after deleting the only Nginx pod, the first request failed (`HTTP 000`, since there is just one replica). The ReplicaSet immediately created `nginx-frontend-...-t2l6m`, and a few seconds later the frontend answered `HTTP 200` again.

**Questions** (the same answers are also in [`README.txt`](README.txt), as section 7.3 asks)

* **What is the role of a Deployment?** A Deployment declares the desired state of a stateless app: the Pod template (image, env, resources, probes) and the number of replicas. It manages ReplicaSets. When the template changes (for example a new image tag), it creates a new ReplicaSet and does a rolling update: it scales the new one up and the old one down step by step, and it can roll back to an earlier revision.
* **What is the role of a ReplicaSet?** A ReplicaSet keeps exactly N Pods matching its label selector running. Its controller loop keeps comparing actual with desired: if a Pod disappears it creates a new one, and if there are too many it deletes some. We normally don't create ReplicaSets directly; the Deployment does (one per template version, visible in `kubectl get rs` in [`12`](docs/outputs/12-update-python-image.txt)).
* **What is the role of a Service?** A Service gives a stable virtual IP and DNS name (`python-backend`, `nginx-frontend`) to a changing set of Pods selected by labels, and load-balances traffic between the *ready* Pods. Pod IPs change whenever a Pod is recreated, but the Service name and port do not, so Nginx and the load generator only need `http://python-backend:8742`. The NodePort Service also exposes the frontend outside the cluster on port 31742 of every node.
* **Why does deleting a Pod not permanently break the application?** The Pod is only one instance of the declared state. After deletion the ReplicaSet sees fewer Pods than desired and immediately creates a replacement. Meanwhile the Service only sends traffic to ready endpoints. For the backend, the other replicas keep answering, so there is no outage. For Nginx (1 replica) there is a few-second gap until the new Pod is ready, and then it works again with the same configuration, because that comes from the ConfigMap, not from the Pod.
* **What happens to the HPA replica count when a Python Pod is deleted?** Nothing. The HPA sets `spec.replicas` of the Deployment, and deleting a Pod doesn't change that number; the ReplicaSet just recreates the Pod to reach it again. In the experiment the HPA was at 5 replicas, a Pod was deleted, and the HPA stayed at 5 while a new 5th Pod was created right away (see [`06`](docs/outputs/06-fault-python.txt)).

## 8b. Configuration and application updates

* **Nginx page** ([`08`](docs/outputs/08-update-nginx.txt)): I edited the `<h1>`, ran `kubectl apply -f k8s/nginx-configmap.yaml` and then `kubectl rollout restart deployment/nginx-frontend`. The new page is served without rebuilding any image. (The restart is needed because `subPath` mounts don't receive ConfigMap updates.)
* **Python image 1.0 → 2.0** ([`12`](docs/outputs/12-update-python-image.txt)): `kubectl -n d4qorh set image deployment/python-backend python=python-homework:2.0`. The pods were replaced one at a time (a new ReplicaSet scaled up while the old one scaled down). A `curl /api/info` loop ran every 0.5 s during the rollout, and all 40 requests succeeded: 15 answered by 1.0 pods and 25 by 2.0 pods. `/api/message` now returns `"Hello from Python 2.0 (rolling update)!"`.
* **Load-generator config**: changed several times in section 5 (patch the ConfigMap, then rollout restart). The new values appear in the first log line of the load generator (`load-generator: url=... interval=... duration=... concurrency=...`) and in the CPU and HPA numbers.

## 9. Helm

Chart: [`helm/webapp`](helm/webapp) (chart name `d4qorhhw`, since Helm chart names should be lowercase). Release name: `webapp`, namespace: `d4qorh`.
Every setting the task lists (images, replicas, resources of all three components, HPA min/max/target, NodePort, load-generator parameters, backend Service port) is in [`values.yaml`](helm/webapp/values.yaml). The namespace is not a chart resource. `deploy.sh` creates it with `--create-namespace`.

```sh
helm lint ./helm/webapp                                   # A – validate
helm template webapp ./helm/webapp --namespace d4qorh     # B – render
./deploy.sh                                               # C – install (or upgrade if it exists)
helm list -n d4qorh                                       # D – inspect
helm status webapp -n d4qorh
helm get values webapp -n d4qorh
# E – edit values.yaml, then
./deploy.sh
helm uninstall webapp -n d4qorh                           # F – remove
```

`deploy.sh` checks that `helm` is installed. It runs `helm install --create-namespace` if the release doesn't exist and `helm upgrade` if it does, then prints `helm status`.

Results:
* A/B: lint passes (only an "icon is recommended" note), and the template renders all 8 resources ([`13`](docs/outputs/13-helm-lint-template.txt)).
* C/D: `Release webapp not found -> installing`, `STATUS: deployed`, `REVISION: 1`. All pods were running and the app answered ([`14`](docs/outputs/14-helm-install.txt)).
* E: I changed `loadGenerator.config.requestInterval` from 1 to 5 and ran `./deploy.sh`. It printed `Release webapp exists -> upgrading`, `REVISION: 2`, and the ConfigMap now contains `REQUEST_INTERVAL: "5"`. Because the load-generator Deployment has a `checksum/config` annotation, it restarted automatically, and the new pod logs `interval=5.0s`. The batches in the log are now about 10 s apart (5 s compute + 5 s pause) ([`15`](docs/outputs/15-helm-upgrade.txt)).
* F: `helm uninstall` removed every resource the release created: the 3 Deployments (and with them their ReplicaSets and Pods), 2 Services, 2 ConfigMaps and the HPA. The **namespace `d4qorh` stays** (`Active`, only the automatic `kube-root-ca.crt` remains in it), because the namespace was created by `--create-namespace` and is not part of the release. Delete it by hand with `kubectl delete namespace d4qorh` ([`16`](docs/outputs/16-helm-uninstall.txt)).
* Running `./deploy.sh` again installed the release fresh (revision 1), and the app worked ([`17`](docs/outputs/17-helm-reinstall.txt)).

## 10. Test results

| # | Test | Result | Evidence |
|---|---|---|---|
| 1 | Frontend | HTML page served | [screenshot](docs/screenshots/frontend.png), [`02`](docs/outputs/02-endpoints.txt) |
| 2 | `/api/message` | `{"application":"Kubernetes homework","message":"Hello from Python!"}` | [`02`](docs/outputs/02-endpoints.txt) |
| 3 | `/api/info` repeatedly | Two hostnames alternate (`...-bj6mc`, `...-c5rfr`) | [`02`](docs/outputs/02-endpoints.txt), [screenshot](docs/screenshots/api-info.png) |
| 4 | `/api/compute` | `?seconds=3` → 3.0 s, 35383 primes. `?seconds=60` is capped at 15.02 s | [`02`](docs/outputs/02-endpoints.txt), [screenshot](docs/screenshots/api-compute.png) |
| 5 | Backend replicas | 2 Running | [`04`](docs/outputs/04-hpa-A-min-replicas.txt) |
| 6 | Metrics | `kubectl top pods/nodes` works | [`03`](docs/outputs/03-loadgen-low.txt), [`10`](docs/outputs/10-hpa-B-scale-up.txt) |
| 7 | More load | Backend CPU 1 % → 36 % → ~450 % | [`05`](docs/outputs/05-loadgen-medium.txt), [`10`](docs/outputs/10-hpa-B-scale-up.txt) |
| 8 | HPA up | 2 → 4 → 5, capped at 5 | [`10`](docs/outputs/10-hpa-B-scale-up.txt) |
| 9 | HPA down | 5 → 2 after about 5 min | [`11`](docs/outputs/11-hpa-C-scale-down.txt) |
| 10 | Delete Python pod | Replacement created, service keeps working | [`06`](docs/outputs/06-fault-python.txt) |
| 11 | Delete Nginx pod | Replacement created, HTTP 200 again | [`07`](docs/outputs/07-fault-nginx.txt) |
| 12 | ConfigMap change | New HTML page, new load-generator parameters | [`08`](docs/outputs/08-update-nginx.txt), [`15`](docs/outputs/15-helm-upgrade.txt) |
| 13 | Image upgrade | Rolling update 1.0 → 2.0, no failed request | [`12`](docs/outputs/12-update-python-image.txt) |
| 14 | Helm install | All resources installed | [`14`](docs/outputs/14-helm-install.txt) |
| 15 | Helm upgrade | Revision 2, new config in the pod | [`15`](docs/outputs/15-helm-upgrade.txt) |
| 16 | Helm uninstall | Release removed, namespace kept | [`16`](docs/outputs/16-helm-uninstall.txt) |

Frontend (served by Nginx from the ConfigMap):

![frontend](docs/screenshots/frontend.png)
