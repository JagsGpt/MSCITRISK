import requests
import json

# Test the API endpoints directly
base_url = "http://localhost:5006"

# First, we need to login to get a session
session = requests.Session()

# Login
login_data = {
    'username': 'admin',
    'password': 'adminpass'
}

print("Testing API endpoints...")
print("=" * 50)

try:
    # Login first
    login_response = session.post(f"{base_url}/login", data=login_data)
    print(f"Login status: {login_response.status_code}")
    
    if login_response.status_code == 200:
        # Test dashboard metrics API
        print("\n1. Testing dashboard metrics API...")
        metrics_response = session.get(f"{base_url}/api/dashboard/metrics")
        print(f"   Status: {metrics_response.status_code}")
        if metrics_response.status_code == 200:
            metrics_data = metrics_response.json()
            print(f"   Data keys: {list(metrics_data.keys())}")
            print(f"   Total risks: {metrics_data.get('total_risks', {}).get('count', 'N/A')}")
        else:
            print(f"   Error: {metrics_response.text}")
        
        # Test impact likelihood matrix API
        print("\n2. Testing impact likelihood matrix API...")
        matrix_response = session.get(f"{base_url}/api/chart_data/impact_likelihood_matrix")
        print(f"   Status: {matrix_response.status_code}")
        if matrix_response.status_code == 200:
            matrix_data = matrix_response.json()
            print(f"   Number of risks: {len(matrix_data)}")
            if matrix_data:
                print(f"   Sample risk: {matrix_data[0]}")
        else:
            print(f"   Error: {matrix_response.text}")
        
        # Test other working API for comparison
        print("\n3. Testing working API (for comparison)...")
        working_response = session.get(f"{base_url}/api/all_risks_for_dashboard")
        print(f"   Status: {working_response.status_code}")
        if working_response.status_code == 200:
            working_data = working_response.json()
            print(f"   Number of risks: {len(working_data)}")
        else:
            print(f"   Error: {working_response.text}")
            
    else:
        print("Failed to login, cannot test APIs")
        
except Exception as e:
    print(f"Error testing APIs: {e}")

print("=" * 50)
print("Test completed.")