import json
import os
from datetime import datetime, timezone
from flask import Flask, jsonify, render_template, request, session, redirect, url_for
import numpy as np  # Added for ML prediction
import requests  # For Telegram alerts

app = Flask(__name__)
app.secret_key = 'your_secret_key_here'

USER_FILE = os.path.join(os.path.dirname(__file__), "users.json")
DATA_FILE = os.path.join(os.path.dirname(__file__), "data.json")  # New: File for historical data storage

# Ensure data.json file exists
if not os.path.exists(DATA_FILE):
    with open(DATA_FILE, "w") as f:
        json.dump([], f)

def load_users():
    if os.path.exists(USER_FILE):
        try:
            with open(USER_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    default_users = {"admin": "password"}
    save_users(default_users)
    return default_users

def save_users(data):
    with open(USER_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f)

# New: Function to load historical data from JSON file
def load_data():
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return []  # Return empty list if file doesn't exist or error

# New: Function to save historical data to JSON file
def save_data(data):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4)

# New: Function to generate energy usage suggestions based on current
def get_suggestion(current):
    if current < 0.06:
        return "Very low usage - System idle or minimal load"
    elif current < 0.08:
        return "Normal usage - Energy consumption is efficient"
    else:
        return "High usage - Consider turning off unnecessary devices"

# New: Function for ML prediction using linear regression
def predict_next_power(historical):
    if len(historical) < 2:
        return 0.0
    # Use last 20 entries or all if less
    powers = [d['power'] for d in historical[-20:]]
    x = np.arange(len(powers))
    y = np.array(powers)
    if len(x) > 1:
        coeffs = np.polyfit(x, y, 1)  # Linear regression
        next_x = len(x)
        prediction = np.polyval(coeffs, next_x)
        prediction = max(0, prediction)
        return round(prediction, 2)
    return 0.0

# ==================== TELEGRAM ALERT FUNCTION ====================
def send_alert(power):
    """
    Send Telegram alert for overload detection
    Args:
        power: Current power consumption in Watts
    """
    try:
        message = f"⚠ Overload detected! Power: {power} W"
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
        payload = {
            "chat_id": TELEGRAM_CHAT_ID,
            "text": message
        }
        response = requests.post(url, json=payload, timeout=5)
        if response.status_code == 200:
            print(f"✓ Telegram alert sent: {message}")
            return True
        else:
            print(f"✗ Failed to send Telegram alert: {response.text}")
            return False
    except Exception as e:
        print(f"✗ Error sending Telegram alert: {e}")
        return False

users = load_users()
historical_data = load_data() 

# ==================== ENERGY & COST CALCULATION ====================
total_energy = 0.0  # Total energy in kWh
ENERGY_COST_PER_UNIT = 5  # Cost per kWh in ₹

# ==================== OVERLOAD DETECTION WITH TIMER ====================
POWER_THRESHOLD = 150  # Threshold in Watts
high_usage_start = None  # Timestamp when power exceeded threshold
alert_sent = False  # Flag to prevent duplicate alerts

# ==================== TELEGRAM ALERT CONFIG ====================
TELEGRAM_BOT_TOKEN = "7928961390:AAFVtzvvQnjGIyp5khNfXgwQtmY5Irv14L0"  # Replace with your bot token
TELEGRAM_CHAT_ID = "7928961390"  # Replace with your chat ID

# 🔥 ADD POWER HERE
latest_data = {
    "voltage": 0.0,
    "current": 0.0,
    "power": 0.0,
    "energy": 0.0,  # NEW: Total energy in kWh
    "cost": 0.0,  # NEW: Estimated cost in ₹
    "suggestion": "",  # Energy usage suggestion
    "prediction": 0.0,  # ML prediction
    "category": "",  # Usage category
    "alert": "",  # Alert message
    "max_power": 0.0,  # Statistics
    "min_power": 0.0,
    "avg_power": 0.0,
    "updated_time": "",  # Last updated time
    "mode": "waiting",
    "updated": None,
}

@app.route("/")
def index():
    if 'logged_in' not in session:
        return redirect(url_for('login'))
    return render_template("index.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")

        if username in users and users[username] == password:
            session['logged_in'] = True
            return redirect(url_for('index'))
        else:
            error = "Invalid credentials"

    return render_template("login.html", error=error)

@app.route("/logout")
def logout():
    session.pop('logged_in', None)
    return redirect(url_for('login'))

# 🔥 DASHBOARD GET
@app.route("/get-data", methods=["GET"])
def get_data():
    return jsonify({
        "voltage": latest_data["voltage"],
        "current": latest_data["current"],
        "power": latest_data["power"],
        "energy": latest_data["energy"],  # NEW: Total energy in kWh
        "cost": latest_data["cost"],  # NEW: Estimated cost in ₹
        "suggestion": latest_data["suggestion"],
        "prediction": latest_data["prediction"],
        "category": latest_data["category"],
        "alert": latest_data["alert"],
        "max_power": latest_data["max_power"],
        "min_power": latest_data["min_power"],
        "avg_power": latest_data["avg_power"],
        "updated_time": latest_data["updated_time"],
    })

# 🔥 ESP32 POST
@app.route("/update-data", methods=["POST"])
def update_data():
    global historical_data, total_energy, high_usage_start, alert_sent
    data = request.get_json(force=True, silent=True) or request.form

    if not data:
        return jsonify({"error": "No data received"}), 400

    try:
        voltage = float(data.get("voltage", 0))
        current = float(data.get("current", 0))
        power = float(data.get("power", 0))
    except:
        return jsonify({"error": "Invalid data"}), 400

    latest_data["voltage"] = round(voltage, 2)
    latest_data["current"] = round(current, 3)
    latest_data["power"] = round(power, 2)
    latest_data["mode"] = "esp32"
    latest_data["updated"] = datetime.now(timezone.utc)

    # ==================== ENERGY & COST CALCULATION ====================
    INTERVAL_SECONDS = 2
    energy_increment = (power * INTERVAL_SECONDS) / 3600000  # Convert to kWh
    total_energy += energy_increment
    latest_data["energy"] = round(total_energy, 4)  # Store total energy in kWh
    latest_data["cost"] = round(total_energy * ENERGY_COST_PER_UNIT, 2)  # Calculate cost in ₹

    # ==================== OVERLOAD DETECTION WITH TIMER ====================
    current_time = datetime.now()
    alert_message = ""
    
    if power > POWER_THRESHOLD:
        if high_usage_start is None:
            # Power just exceeded threshold - start timer
            high_usage_start = current_time
            alert_sent = False
            alert_message = f"High usage started: {power}W"
        else:
            # Power is still above threshold - check duration
            duration = (current_time - high_usage_start).total_seconds()
            if duration > 60 and not alert_sent:
                # Duration exceeded 60 seconds and alert not sent
                send_alert(power)
                alert_sent = True
                alert_message = f"⚠ Overload alert sent! Power: {power}W for {duration:.0f}s"
            else:
                alert_message = f"High usage: {power}W for {duration:.0f}s"
    else:
        # Power is below threshold - reset timer and flag
        if high_usage_start is not None:
            high_usage_start = None
            alert_sent = False
            alert_message = "Power returned to normal levels"

    latest_data["alert"] = alert_message

    # ==================== GENERATE SUGGESTIONS & CATEGORY ====================
    suggestion = get_suggestion(latest_data["current"])
    latest_data["suggestion"] = suggestion

    power_val = latest_data["power"]
    if power_val < 10:
        category = "Efficient"
    elif power_val < 20:
        category = "Moderate"
    else:
        category = "High Usage"
    latest_data["category"] = category.upper()

    # ==================== SET UPDATED TIME ====================
    latest_data["updated_time"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # ==================== STORE HISTORICAL DATA ====================
    new_entry = {
        "voltage": latest_data["voltage"],
        "current": latest_data["current"],
        "power": latest_data["power"],
        "energy": latest_data["energy"],  # Store energy in history
        "cost": latest_data["cost"],  # Store cost in history
        "suggestion": suggestion,
        "timestamp": latest_data["updated"].isoformat()
    }
    historical_data.append(new_entry)
    latest_data["prediction"] = predict_next_power(historical_data)

    # ==================== CALCULATE STATISTICS ====================
    last_20 = historical_data[-20:] if len(historical_data) >= 20 else historical_data
    if last_20:
        powers = [d['power'] for d in last_20]
        latest_data["max_power"] = round(max(powers), 2)
        latest_data["min_power"] = round(min(powers), 2)
        latest_data["avg_power"] = round(sum(powers) / len(powers), 2)
    else:
        latest_data["max_power"] = 0.0
        latest_data["min_power"] = 0.0
        latest_data["avg_power"] = 0.0
    
    # Limit to last 100 entries
    if len(historical_data) > 100:
        historical_data = historical_data[-100:]
    
    save_data(historical_data)

    return jsonify({"status": "updated", "energy": latest_data["energy"], "cost": latest_data["cost"]})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
