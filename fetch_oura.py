import os
import json
import urllib.request
import urllib.parse
from datetime import datetime, timedelta, timezone

CLIENT_ID = os.environ["OURA_CLIENT_ID"]
CLIENT_SECRET = os.environ["OURA_CLIENT_SECRET"]
REFRESH_TOKEN = os.environ["OURA_REFRESH_TOKEN"]
HEADERS = {"User-Agent": "RunningDashboard/1.0"}

# Adjust if you know your exact tested max HR (220 - 23 = 197)
MAX_HR = 197

def api_get(url, access_token):
    req = urllib.request.Request(
        url, headers={**HEADERS, "Authorization": f"Bearer {access_token}"}
    )
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read().decode())

def api_get_all(base_url, params, access_token):
    results = []
    next_token = None
    while True:
        q = dict(params)
        if next_token:
            q["next_token"] = next_token
        resp = api_get(f"{base_url}?{urllib.parse.urlencode(q)}", access_token)
        results.extend(resp.get("data", []))
        next_token = resp.get("next_token")
        if not next_token:
            break
    return results
    
def get_zone(bpm):
    pct = bpm / MAX_HR
    if pct >= 0.90: return "z5"
    if pct >= 0.80: return "z4"
    if pct >= 0.70: return "z3"
    if pct >= 0.60: return "z2"
    if pct >= 0.50: return "z1"
    return "z0"

def parse_iso(ts):
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))

# 1. Refresh OAuth token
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
with open("new_token.txt", "w") as f:
    f.write(tokens["refresh_token"])

# 2. Fetch last 180 days of workouts
now = datetime.now(timezone.utc)
start_date = (now - timedelta(days=180)).strftime("%Y-%m-%d")
end_date = (now + timedelta(days=1)).strftime("%Y-%m-%d")

workouts = api_get_all(
    "https://api.ouraring.com/v2/usercollection/workout",
    {"start_date": start_date, "end_date": end_date},
    access_token,
)

# testing here
dec = [w for w in workouts if (w.get("day") or "") >= "2026-12-01"]
print(f"Total: {len(workouts)} | Dec: {len(dec)}", [(w.get("day"), w.get("activity"), w.get("source")) for w in dec])

run_types = {"running", "outdoor_run", "treadmill_running", "trail_running"}
runs = []

for w in workouts:
    if w.get("activity") not in run_types:
        continue

    start_dt = parse_iso(w["start_datetime"])
    end_dt = parse_iso(w["end_datetime"])
    duration_sec = max((end_dt - start_dt).total_seconds(), 1)
    duration_min = duration_sec / 60.0
    distance_m = w.get("distance") or 0
    miles = distance_m / 1609.344

    # Fetch HR samples for this workout's window
    qs = urllib.parse.urlencode({
        "start_datetime": w["start_datetime"],
        "end_datetime": w["end_datetime"],
    })
    hr_samples = []
    try:
        hr_resp = api_get(f"https://api.ouraring.com/v2/usercollection/heartrate?{qs}", access_token)
        hr_samples = sorted(hr_resp.get("data", []), key=lambda x: x["timestamp"])
    except Exception:
        pass

    zones = {"z1": 0.0, "z2": 0.0, "z3": 0.0, "z4": 0.0, "z5": 0.0}
    bpms = [s["bpm"] for s in hr_samples if s.get("bpm")]
    avg_hr = round(sum(bpms) / len(bpms), 1) if bpms else None
    max_hr = max(bpms) if bpms else None

    if bpms:
        counts = {"z0": 0, "z1": 0, "z2": 0, "z3": 0, "z4": 0, "z5": 0}
        for b in bpms:
            counts[get_zone(b)] += 1
        total_samples = len(bpms)
        for z in zones:
            zones[z] = round((counts[z] / total_samples) * duration_min, 1)

    # Efficiency Factor: (meters/min) / avg_hr * 100
    ef = None
    if distance_m > 0 and avg_hr:
        speed_mpm = distance_m / duration_min
        ef = round((speed_mpm / avg_hr) * 100, 1)

    pace_min_per_mile = round(duration_min / miles, 2) if miles > 0 else None

    runs.append({
        "id": w.get("id"),
        "day": w.get("day"),
        "start_datetime": w.get("start_datetime"),
        "activity": w.get("activity"),
        "label": w.get("label") or w.get("activity", "Run").replace("_", " ").title(),
        "miles": round(miles, 2),
        "duration_min": round(duration_min, 1),
        "pace_min_per_mile": pace_min_per_mile,
        "calories": round(w.get("calories") or 0),
        "avg_hr": avg_hr,
        "max_hr": max_hr,
        "efficiency": ef,
        "zones": zones,
        "hr_series": [
            {"t": s["timestamp"], "bpm": s["bpm"]} for s in hr_samples if s.get("bpm")
        ],
    })

runs.sort(key=lambda r: r["start_datetime"])

with open("data.json", "w") as f:
    json.dump({
        "updated_at": now.isoformat(),
        "max_hr_setting": MAX_HR,
        "runs": runs,
    }, f, indent=2)
