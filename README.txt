Fault tolerance - explanations (D4QORH)
=======================================

What is the role of a Deployment?
  A Deployment declares the desired state of a stateless app: which Pod template
  (image, env, resources, probes) and how many replicas. It manages ReplicaSets.
  When the template changes (for example a new image tag), it creates a new
  ReplicaSet and does a rolling update: it scales the new one up and the old one
  down step by step, and it can roll back to an earlier revision.

What is the role of a ReplicaSet?
  A ReplicaSet keeps exactly N Pods matching its label selector running. Its
  controller loop keeps comparing actual with desired: if a Pod disappears it
  creates a new one, and if there are too many it deletes some. We normally
  don't create ReplicaSets directly; the Deployment does (one per template version).

What is the role of a Service?
  A Service gives a stable virtual IP and DNS name (python-backend,
  nginx-frontend) to a changing set of Pods selected by labels, and load-balances
  traffic between the ready Pods. Pod IPs change whenever a Pod is recreated, but
  the Service name and port do not, so Nginx and the load generator only need
  "http://python-backend:8742". A NodePort Service also exposes the app outside
  the cluster on a fixed port of every node (31742).

Why does deleting a Pod not permanently break the application?
  The Pod is only one instance of the declared state. After deletion the
  ReplicaSet sees fewer Pods than desired and immediately creates a replacement
  (see docs/outputs/06 and 07). Meanwhile the Service sends traffic only to
  ready endpoints: for the backend the other replicas keep answering, so there
  is no outage. For Nginx (1 replica) there is a few-second gap until the new Pod
  is ready, then it works again with the same config (from the ConfigMap).

What happens to the HPA replica count when a Python Pod is deleted?
  Nothing. The HPA sets spec.replicas of the Deployment. Deleting a Pod doesn't
  change that number; the ReplicaSet simply recreates the Pod to reach it again.
  In the experiment the HPA was at 5 replicas, a Pod was deleted, and the HPA
  stayed at 5 while a 5th Pod was created right away. (The new Pod's CPU usage
  is included in the next HPA calculation as usual.)
