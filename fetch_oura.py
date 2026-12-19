import os
import json
import urllib.request
import urllib.parse
from datetime import datetime, timedelta

CLIENT_ID = os.environ["OURA_CLIENT_ID"]
CLIENT_SECRET = os.environ["OURA_CLIENT_SECRET"]
REFRESH_TOKEN = os.environ["OURA_REFRESH_TOKEN"]
HEADERS = {"User-Agent": "RunningDashboard/1.0"}

# 1. Refresh token
token_data = urllib.parse.urlencode({
    "grant_type": "refresh_token",
    "refresh_token": REFRESH_TOKEN,
    "client_id": CLIENT_ID,
    "client_secret": CLIENT_SECRET,
}).encode("utf-8")

req = urllib.request.Request(
    "https://api.ouraring.com/oauth/token",
    data=token_data,
    headers={**HEADERS, "Content-Type": "application/x-www-form-urlencoded"},
)
with urllib.request.urlopen(req) as resp:
    tokens = json.loads(resp.read().decode())

access_token = tokens["access_token"]
new_refresh_token = tokens["refresh_token"]

# Save new refresh token for GitHub Actions to update the secret
with open("new_token.txt", "w") as f:
    f.write(new_refresh_token)

# 2. Fetch last 90 days of workouts
start_date = (datetime.utcnow() - timedelta(days=90)).strftime("%Y-%m-%d")
end_date = datetime.utcnow().strftime("%Y-%m-%d")
url = f"https://api.ouraring.com/v2/usercollection/workout?start_date={start_date}&end_date={end_date}"

req = urllib.request.Request(
    url,
    headers={**HEADERS, "Authorization": f"Bearer {access_token}"},
)
with urllib.request.urlopen(req) as resp:
    workouts = json.loads(resp.read().decode()).get("data", [])

runs = [w for w in workouts if w.get("activity") in ("running", "outdoor_run", "treadmill_running")]

with open("data.json", "w") as f:
    json.dump({"updated_at": datetime.utcnow().isoformat() + "Z", "runs": runs}, f, indent=2)
