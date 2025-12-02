# **Secure Developer Access: Kubernetes, Telepresence & Keycloak SSO**

## **1. The Problem: "The Kubeconfig Risk"**

In a standard development workflow using **Telepresence**, developers need a valid `kubeconfig` file to intercept traffic and debug services.

  * **Current State ("God Mode"):** To onboard a developer, you share a `kubeconfig` with `cluster-admin` privileges.
  * **The Risk:**
      * **No Revocation:** If a developer leaves or is compromised, you cannot lock them out without rotating the entire cluster's certificate authority (which breaks everyone's access).
      * **No Audit Trail:** Every action shows up in logs as `system:admin` or the generic user, making it impossible to know *who* deleted a production database.
      * **Excessive Privilege:** A junior dev needing only "read" access gets "destroy" access.

## **2. The Solution: Identity-Aware Access (OIDC)**

Instead of sharing a static "key," we configure Kubernetes to ask for a **Passport (ID Token)**.

  * **Telepresence** still works exactly as before.
  * **Keycloak** acts as the Passport Office (SSO).
  * **Kubernetes** validates the passport and checks the user's specific Group (RBAC) before allowing the Telepresence connection.

**Architecture Flow:**

1.  Developer runs `kubectl` or `telepresence connect`.
2.  Browser opens -\> Developer logs in via Keycloak.
3.  Keycloak issues a temporary token (5-minute life).
4.  Kubernetes grants access based on the user's **Group** (e.g., `developers` vs `sre`).

-----

## **3. Implementation Guide**

### **Prerequisites**

  * Minikube (Simulating the Cluster)
  * Docker (Hosting the Identity Provider)
  * WSL 2 (Environment)

### **Phase 1: The Identity Provider (Keycloak)**

We run Keycloak external to the cluster to avoid circular dependency issues during boot.

**1. Start Keycloak**

```bash
docker run -d --name external-keycloak \
  -p 8080:8080 \
  -e KEYCLOAK_ADMIN=admin \
  -e KEYCLOAK_ADMIN_PASSWORD=admin \
  quay.io/keycloak/keycloak:26.0.0 \
  start-dev
```

**2. Configure Realm & Client**

  * **Realm:** `k8s-demo` (Case Sensitive\!)
  * **Client:** `terminal-app`
      * *Access Type:* Public
      * *Valid Redirect URIs:* `*` (For local dev only)
      * *Web Origins:* `*`
  * **Crucial Setting (Group Mapper):**
      * Go to **Client Scopes** -\> `terminal-app-dedicated` -\> **Add Mapper** -\> **Group Membership**.
      * Token Claim Name: `groups`
      * Add to ID Token: **ON**

**3. Create User & Group**

  * **Group:** `cluster-admins`
  * **User:** `alice` (Add to group `cluster-admins`).

-----

### **Phase 2: The Network Bridge (The "Trojan Horse")**

To ensure the Minikube API server can reach Keycloak reliably, we attach Keycloak to Minikube's internal Docker network.

**1. Create the Minikube Network**
Start and stop Minikube once to generate the network.

```bash
minikube start
minikube stop
```

**2. Attach Keycloak to the Network**

```bash
docker network connect minikube external-keycloak
```

**3. Map Hostname (WSL)**
Ensure your local terminal can resolve the internal container name.

```bash
echo "127.0.0.1 external-keycloak" | sudo tee -a /etc/hosts
```

-----

### **Phase 3: Cluster Configuration (OIDC Enablement)**

Start the cluster with OIDC flags pointing to the Keycloak container on the shared network.

```bash
minikube start \
  --extra-config=apiserver.oidc-issuer-url=http://external-keycloak:8080/realms/k8s-demo \
  --extra-config=apiserver.oidc-client-id=terminal-app \
  --extra-config=apiserver.oidc-username-claim=preferred_username \
  --extra-config=apiserver.oidc-groups-claim=groups
```

-----

### **Phase 4: Access Control (RBAC)**

Define **who** can do **what**. We map the Keycloak Group (`cluster-admins`) to a Kubernetes Role.

**Apply this YAML as Admin:**

```yaml
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRoleBinding
metadata:
  name: oidc-cluster-admin
roleRef:
  apiGroup: rbac.authorization.k8s.io
  kind: ClusterRole
  name: cluster-admin  # Grants full control
subjects:
- kind: Group
  name: cluster-admins # Matches the Keycloak Group
  apiGroup: rbac.authorization.k8s.io
```

-----

## **4. The Developer Experience (Onboarding)**

### **Step 1: Install Plugin**

The developer installs `kubelogin` to handle the browser handshake.

```bash
kubectl krew install oidc-login
```

### **Step 2: Configure Kubeconfig**

Instead of giving them a static key, you give them this configuration command. This sets up the "On-Demand" login.

```bash
kubectl config set-credentials oidc-user \
  --exec-api-version=client.authentication.k8s.io/v1beta1 \
  --exec-command=kubectl-oidc_login \
  --exec-arg=get-token \
  --exec-arg=--oidc-issuer-url=http://external-keycloak:8080/realms/k8s-demo \
  --exec-arg=--oidc-client-id=terminal-app \
  --exec-arg=--insecure-skip-tls-verify
```

### **Step 3: Daily Workflow (Telepresence)**

1.  **Developer Action:** Alice runs Telepresence to debug.
    ```bash
    telepresence connect
    ```
2.  **Authentication:**
      * Telepresence triggers `kubectl`.
      * `kubectl` sees no active session and launches the **Keycloak Login Page**.
      * Alice logs in as `alice`.
3.  **Authorization:**
      * Keycloak issues a token stamped with `Group: cluster-admins`.
      * Kubernetes validates the token and allows the connection.
4.  **Work:** Alice creates intercepts and debugs services securely.

-----

## **5. Security Operations**

### **How to Revoke Access**

**Scenario:** Alice leaves the company.

1.  **Action:** Go to Keycloak Admin Console -\> Users -\> Alice -\> **Disable User**.
2.  **Result:**
      * Alice's current session expires in 5 minutes (default token life).
      * The next time she runs `telepresence connect`, Keycloak rejects her login.
      * She is locked out **without** changing the cluster config.

### **How to Audit**

**Scenario:** A database was deleted.

1.  **Action:** Check Kubernetes Audit Logs.
2.  **Result:** You will see:
    `User "alice" with group "cluster-admins" deleted resource "persistentvolume/db-data"`
    *(Instead of the anonymous `system:admin`)*.