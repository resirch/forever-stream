#!/usr/bin/env python3
"""Test script to validate Twitch access token and configuration."""
import os
import sys
import requests

# Load environment variables from .env file manually
def load_env_file():
    """Load .env file manually."""
    env_path = os.path.join(os.path.dirname(__file__), '.env')
    if os.path.exists(env_path):
        with open(env_path, 'r') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    key, value = line.split('=', 1)
                    key = key.strip()
                    value = value.strip().strip('"').strip("'")
                    os.environ[key] = value

load_env_file()

def test_twitch_token():
    """Test Twitch token and configuration."""
    print("=" * 60)
    print("Twitch Token Validation Test")
    print("=" * 60)
    
    # Get environment variables
    client_id = os.getenv("TWITCH_CLIENT_ID", "").strip()
    access_token = os.getenv("TWITCH_ACCESS_TOKEN", "").strip()
    channel_name = os.getenv("TWITCH_CHANNEL_NAME", "").strip()
    
    # Debug: Show first/last few characters (for troubleshooting)
    print(f"\n   Debug - Client ID (first 10 chars): {client_id[:10]}...")
    print(f"   Debug - Token (first 10 chars): {access_token[:10]}...")
    print(f"   Debug - Token (last 10 chars): ...{access_token[-10:]}")
    print(f"   Debug - Token contains whitespace: {any(c.isspace() for c in access_token)}")
    has_quotes = '"' in access_token or "'" in access_token
    print(f"   Debug - Token contains quotes: {has_quotes}")
    print(f"   Debug - Token repr: {repr(access_token[:20])}...")
    
    # Check if variables are set
    print("\n1. Checking environment variables...")
    if not client_id:
        print("   ❌ TWITCH_CLIENT_ID is not set or empty")
        return False
    else:
        print(f"   ✓ TWITCH_CLIENT_ID is set (length: {len(client_id)})")
    
    if not access_token:
        print("   ❌ TWITCH_ACCESS_TOKEN is not set or empty")
        return False
    else:
        print(f"   ✓ TWITCH_ACCESS_TOKEN is set (length: {len(access_token)})")
    
    if not channel_name:
        print("   ❌ TWITCH_CHANNEL_NAME is not set or empty")
        return False
    else:
        print(f"   ✓ TWITCH_CHANNEL_NAME is set: {channel_name}")
    
    # Check token format
    print("\n2. Checking token format...")
    if access_token.startswith("oauth:"):
        print("   ⚠ Token starts with 'oauth:' prefix, will be stripped")
        access_token = access_token[7:]
    elif access_token.startswith("Bearer "):
        print("   ⚠ Token starts with 'Bearer ' prefix, will be stripped")
        access_token = access_token[7:]
    
    if len(access_token) < 20:
        print(f"   ⚠ Token appears to be too short ({len(access_token)} chars). Twitch tokens are typically 30+ characters.")
    else:
        print(f"   ✓ Token length looks reasonable ({len(access_token)} chars)")
    
    # Validate token with Twitch API
    print("\n3. Validating token with Twitch API...")
    try:
        url = "https://id.twitch.tv/oauth2/validate"
        # Try OAuth format first (for validation endpoint)
        headers = {"Authorization": f"OAuth {access_token}"}
        response = requests.get(url, headers=headers, timeout=10)
        
        # If OAuth fails, try Bearer format
        if response.status_code == 401:
            print("   ⚠ OAuth format failed, trying Bearer format...")
            headers = {"Authorization": f"Bearer {access_token}"}
            response = requests.get(url, headers=headers, timeout=10)
        
        if response.status_code == 200:
            data = response.json()
            user_login = data.get('login', 'unknown')
            client_id_from_token = data.get('client_id', 'unknown')
            scopes = data.get('scopes', [])
            
            print(f"   ✓ Token is VALID")
            print(f"   ✓ User: {user_login}")
            print(f"   ✓ Client ID from token: {client_id_from_token}")
            print(f"   ✓ Scopes: {', '.join(scopes) if scopes else 'None'}")
            
            # Check if client ID matches
            if client_id_from_token != client_id:
                print(f"   ⚠ WARNING: Client ID from token ({client_id_from_token}) doesn't match TWITCH_CLIENT_ID ({client_id})")
                print(f"   ⚠ This may cause issues. Make sure they match.")
            else:
                print(f"   ✓ Client ID matches")
            
            # Check for required scopes
            required_scopes = ['moderator:read:chatters']
            missing_scopes = [scope for scope in required_scopes if scope not in scopes]
            if missing_scopes:
                print(f"   ⚠ WARNING: Missing required scopes: {', '.join(missing_scopes)}")
                print(f"   ⚠ Viewer tracking may not work properly.")
                print(f"   ⚠ Generate a new token with these scopes at: https://twitchtokengenerator.com/")
            else:
                print(f"   ✓ All required scopes are present")
                
        elif response.status_code == 401:
            print("   ❌ Token is INVALID or EXPIRED")
            print("   ❌ Status: 401 Unauthorized")
            print("   ❌ Generate a new token at: https://twitchtokengenerator.com/")
            return False
        else:
            print(f"   ❌ Unexpected status code: {response.status_code}")
            print(f"   Response: {response.text[:200]}")
            return False
            
    except requests.exceptions.RequestException as e:
        print(f"   ❌ Error validating token: {e}")
        return False
    
    # Test getting channel ID
    print("\n4. Testing channel ID retrieval...")
    try:
        url = "https://api.twitch.tv/helix/users"
        params = {"login": channel_name}
        headers = {
            "Client-ID": client_id,
            "Authorization": f"Bearer {access_token}"
        }
        response = requests.get(url, params=params, headers=headers, timeout=10)
        
        if response.status_code == 200:
            data = response.json()
            users = data.get("data", [])
            if users:
                channel_id = users[0]["id"]
                print(f"   ✓ Channel ID retrieved: {channel_id}")
                print(f"   ✓ Channel name: {users[0].get('display_name', channel_name)}")
            else:
                print(f"   ❌ Channel '{channel_name}' not found")
                return False
        elif response.status_code == 401:
            print("   ❌ Authentication failed (401)")
            print("   ❌ Check your TWITCH_CLIENT_ID and TWITCH_ACCESS_TOKEN")
            return False
        else:
            print(f"   ❌ Unexpected status code: {response.status_code}")
            print(f"   Response: {response.text[:200]}")
            return False
            
    except requests.exceptions.RequestException as e:
        print(f"   ❌ Error getting channel ID: {e}")
        return False
    
    # Test getting chatters (if scope is available)
    print("\n5. Testing chatters list retrieval...")
    try:
        url = "https://api.twitch.tv/helix/chat/chatters"
        params = {
            "broadcaster_id": users[0]["id"],
            "moderator_id": users[0]["id"],
            "first": 10
        }
        headers = {
            "Client-ID": client_id,
            "Authorization": f"Bearer {access_token}"
        }
        response = requests.get(url, params=params, headers=headers, timeout=10)
        
        if response.status_code == 200:
            data = response.json()
            chatters = data.get("data", [])
            print(f"   ✓ Successfully retrieved chatters list ({len(chatters)} chatters)")
        elif response.status_code == 401:
            print("   ❌ Authentication failed (401)")
            print("   ❌ Token may be missing 'moderator:read:chatters' scope")
            return False
        elif response.status_code == 403:
            print("   ⚠ Forbidden (403) - Token must belong to broadcaster or moderator")
            print("   ⚠ This is expected if token doesn't have moderator access")
        else:
            print(f"   ⚠ Unexpected status code: {response.status_code}")
            print(f"   Response: {response.text[:200]}")
            
    except requests.exceptions.RequestException as e:
        print(f"   ⚠ Error getting chatters: {e}")
    
    print("\n" + "=" * 60)
    print("✓ All critical tests passed!")
    print("=" * 60)
    return True

def print_instructions():
    """Print instructions for fixing token issues."""
    print("\n" + "=" * 60)
    print("HOW TO FIX TOKEN ISSUES")
    print("=" * 60)
    print("\n1. Generate a new Twitch OAuth token:")
    print("   Visit: https://twitchtokengenerator.com/")
    print("\n2. Required scopes:")
    print("   - moderator:read:chatters (for viewer tracking)")
    print("   - chat:read (for chat monitoring)")
    print("   - chat:edit (for chat commands)")
    print("\n3. Update your .env file:")
    print("   TWITCH_ACCESS_TOKEN=your_new_token_here")
    print("   (Do NOT include 'oauth:' prefix)")
    print("\n4. Make sure TWITCH_CLIENT_ID matches the app that generated the token")
    print("\n5. Run this test script again to verify:")
    print("   python3 test_twitch_token.py")
    print("=" * 60)

if __name__ == "__main__":
    success = test_twitch_token()
    if not success:
        print_instructions()
    sys.exit(0 if success else 1)

