import sys
import json
import base64

def check_access(token_string):
    try:
        # 1. Decode the Token (The "Passport Check")
        # JWTs are 3 parts separated by dots. The middle part is the data.
        payload_part = token_string.split('.')[1]
        # Fix padding for base64 decoding
        padding = '=' * (4 - len(payload_part) % 4)
        payload_decoded = base64.urlsafe_b64decode(payload_part + padding).decode('utf-8')
        payload = json.loads(payload_decoded)

        user = payload.get('preferred_username', 'Unknown')
        groups = payload.get('groups', [])

        print(f"\n--- INSPECTING REQUEST FROM: {user} ---")
        
        # 2. The RBAC Check (The "List Check")
        # In real K8s, this is the ClusterRoleBinding
        REQUIRED_GROUP = "cluster-admins"

        if REQUIRED_GROUP in groups:
            print(f"✅ ACCESS GRANTED: User '{user}' is in group '{REQUIRED_GROUP}'.")
            print("   -> Telepresence Connected.")
            print("   -> Connecting to Namespace: default")
        else:
            print(f"❌ ACCESS DENIED: User '{user}' is NOT in group '{REQUIRED_GROUP}'.")
            print(f"   -> Current Groups: {groups}")
            print("   -> HTTP 403 Forbidden")

    except Exception as e:
        print(f"❌ ERROR: Invalid Token format. {e}")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 k8s-gatekeeper.py <TOKEN_STRING>")
    else:
        check_access(sys.argv[1])
