"""
SmartWatchBLE Receiver - THRESHOLD MERGE WITH TIME-SYNC + PER-ANOMALY BLE ALERTS + BACKEND
- Sends TIME=<epoch> to watch over BLE.
- Sends <CODE>=1\\n when anomaly score >= 50 and <CODE>=0\\n when cleared.
- Sends processed health data (HR, SpO2, Temp, riskScore) to backend via Socket.IO.
"""

import asyncio
import csv
import os
import time
import numpy as np
from datetime import datetime
from collections import deque
from bleak import BleakScanner, BleakClient
import socketio

# =============================================================
# CONFIG
# =============================================================
DEVICE_NAME = "SmartWatchBLE"
SERVICE_UUID = "12345678-1234-5678-1234-56789abcdef0"
DATA_CHAR_UUID = "12345678-1234-5678-1234-56789abcdef1"
CMD_CHAR_UUID  = "12345678-1234-5678-1234-56789abcdef2"

CSV_FOLDER = "IMU_Temp_Heart"
CSV_FILE = os.path.join(CSV_FOLDER, "detection_all_final_ble.csv")
INTERVAL = 60  # seconds per saved row

ANOMALIES = [
    "Tachycardia", "Bradycardia", "Asthma",
    "SleepApnea", "Fever", "Infection", "Flu",
    "HeatStroke", "InfectionOnset", "Hypothermia",
    "RLS", "Anxiety", "SleepFragment",
    "ViralInfection", "SepsisEarly", "PanicAttack", "Arrhythmia"
]

ANOMALY_CODES = {
    "Tachycardia": "TAR",
    "Bradycardia": "BRD",
    "Asthma": "AST",
    "SleepApnea": "SAP",
    "Fever": "FVR",
    "Infection": "INF",
    "Flu": "FLU",
    "HeatStroke": "HST",
    "InfectionOnset": "ION",
    "Hypothermia": "HYP",
    "RLS": "RLS",
    "Anxiety": "ANX",
    "SleepFragment": "SFG",
    "ViralInfection": "VIR",
    "SepsisEarly": "SEP",
    "PanicAttack": "PAN",
    "Arrhythmia": "ARR"
}

os.makedirs(CSV_FOLDER, exist_ok=True)

if not os.path.exists(CSV_FILE):
    with open(CSV_FILE, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "Timestamp","Mean_Acc","Mean_Gyro","Mean_Mag",
            "Temperature","HeartRate","SpO2","SleepStage",
            *ANOMALIES
        ])

# =============================================================
# BUFFERS & STATE
# =============================================================
acc_vals, gyro_vals, mag_vals = [], [], []
temps, hrs, spo2s = [], [], []

hr_window = deque(maxlen=120)
spo2_window = deque(maxlen=120)

minute_counter = 0
last_packet = None

anomaly_state = {name: False for name in ANOMALIES}

# =============================================================
# SOCKET.IO CLIENT
# =============================================================
MODEL_SECRET = "super-secret-ml-token"  # must match MODEL_SECRET in server.js
USER_ID = "67b090d71f48e103bed52f93"   # TODO: put real MongoDB _id here

sio = socketio.Client(reconnection=True)

@sio.event
def connect():
    print("✅ Socket.IO connected to backend")

@sio.event
def disconnect():
    print("🔌 Socket.IO disconnected from backend")

def connect_socket():
    """Try connecting once; errors are logged but don't crash BLE."""
    global sio
    if sio.connected:
        return
    try:
        sio.connect(
            "http://localhost:8000",
            auth={"modelSecret": MODEL_SECRET},
        )
    except Exception as e:
        print("❌ Socket.IO connection failed:", e)


def send_to_backend(hr, spo2, temp, risk_score, anomaly_scores=None):
    """
    Send health data + optional anomaly scores to backend.
    anomaly_scores must be a dict like {"Fever": 82, "Asthma": 33}.
    """
    if not sio.connected:
        connect_socket()
        if not sio.connected:
            print("⚠️ Still not connected to backend, skipping emit")
            return

    payload = {
        "userId": USER_ID,
        "heartRate": hr,
        "spo2": spo2,
        "temp": temp,
        "riskScore": risk_score,
        "anomalies": anomaly_scores or {},
        "chartData": [],  # optional, backend supports it
    }

    try:
        sio.emit("newReportData", payload)
        print("📤 Sent data to backend:", payload)
    except Exception as e:
        print("⚠️ Failed to send data:", e)

# =============================================================
# HELPERS
# =============================================================
def compute_variance(data):
    return float(np.var(data)) if len(data) else 0.0

def safe_float(x, fallback=np.nan):
    try:
        return float(x)
    except:
        return float(fallback)

def load_last_10_rows():
    if not os.path.exists(CSV_FILE):
        return []
    rows = []
    with open(CSV_FILE, "r") as f:
        reader = list(csv.reader(f))
    for row in reversed(reader[1:]):
        try:
            hr = safe_float(row[5])
            spo = safe_float(row[6])
            if hr > 30 and spo > 50:
                rows.append(row)
        except:
            continue
        if len(rows) == 10:
            break
    rows.reverse()
    return rows

def compute_arrhythmia_score(hr_vals):
    hr_vals = [h for h in hr_vals if h > 30]
    if len(hr_vals) < 5:
        return 0
    rr = 60000.0 / np.array(hr_vals)
    dif = np.diff(rr)
    score = 0
    if np.std(dif) > 50:
        score += 40
    if np.std(rr) > 80:
        score += 40
    if np.mean(np.abs(dif) > 50) > 0.2:
        score += 20
    return int(min(score, 100))

def disease_model(rows):
    if len(rows) < 5:
        return {a: "" for a in ANOMALIES}
    try:
        hr_vals = np.array([safe_float(r[5]) for r in rows])
        spo_vals = np.array([safe_float(r[6]) for r in rows])
        temp_vals = np.array([safe_float(r[4]) for r in rows])
        if not (np.isfinite(hr_vals).all() and np.isfinite(spo_vals).all()):
            return {a: "" for a in ANOMALIES}

        mean_hr = float(np.mean(hr_vals))
        std_hr = float(np.std(hr_vals))
        mean_temp = float(np.mean(temp_vals))

        def interp(x, xp, fp):
            try:
                val = np.interp(x, xp, fp)
                return int(np.clip(round(val), 0, 100))
            except Exception:
                return 0

        res = {
            "Tachycardia":   interp(mean_hr, [90,130], [20,100]),
            "Bradycardia":   interp(mean_hr, [55,40],  [10,100]),
            "Asthma":        interp(std_hr,  [5,20],  [10,80]),
            "SleepApnea":    interp(std_hr,  [5,30],  [20,100]),
            "Fever":         interp(mean_temp,[37,38.5],[20,100]),
            "Infection":     interp(mean_temp,[37,39], [20,100]),
            "Flu":           interp(mean_temp,[37,38.5],[10,95]),
            "HeatStroke":    interp(mean_temp,[37.5,40],[10,100]),
            "InfectionOnset":interp(std_hr,  [4,15],  [15,90]),
            "Hypothermia":   interp(mean_temp,[36,34],[10,100]),
            "RLS":           interp(std_hr, [5,25], [10,95]),
            "Anxiety":       interp(std_hr, [5,25], [10,90]),
            "SleepFragment": interp(std_hr, [5,25], [10,90]),
            "ViralInfection":interp(mean_temp,[37,39],[10,100]),
            "SepsisEarly":   interp(mean_temp,[37.5,40],[10,100]),
            "PanicAttack":   interp(std_hr, [5,25], [10,100]),
            "Arrhythmia":    compute_arrhythmia_score(hr_vals)
        }
        return res
    except Exception as e:
        print("Anomaly error:", e)
        return {a: "" for a in ANOMALIES}
    
def fake_scores(scores):
    faked = {}
    for a, v in scores.items():
        # If value is empty or not an integer → keep as ""
        if v == "" or not isinstance(v, int):
            faked[a] = ""
        else:
            # Cap score at 10 for CSV
            faked[a] = min(v, 10)
    return faked


def classify_sleep(mean_hr, hr_std, imu_var, not_worn):
    baseline = 75
    if not_worn:
        return "Not worn"
    if imu_var > 0.5:
        return "Wake"
    if imu_var > 0.1 and mean_hr < baseline - 5:
        return "Light"
    if imu_var < 0.05 and mean_hr < baseline - 10:
        return "Deep"
    if imu_var < 0.1 and hr_std > 3:
        return "REM"
    return "Undefined"

# =============================================================
# PARSE PACKETS
# =============================================================
def parse_packet(pkt):
    global acc_vals, gyro_vals, mag_vals, temps, hrs, spo2s, hr_window, spo2_window
    try:
        parts = pkt.split("|")
        data = {}
        for p in parts:
            if "=" in p:
                k, v = p.split("=", 1)
                data[k] = v
        acc  = float(data.get("ACC", "0"))
        gyr  = float(data.get("GYR", "0"))
        mag  = float(data.get("MAG", "0"))
        temp = safe_float(data.get("TEMP", "nan"))
        hr   = safe_float(data.get("HR", "nan"))
        spo2 = safe_float(data.get("SPO2", "nan"))

        acc_vals.append(acc)
        gyro_vals.append(gyr)
        mag_vals.append(mag)
        temps.append(temp)

        if hr > 30:
            hrs.append(hr)
            hr_window.append(hr)
        if spo2 > 50:
            spo2s.append(spo2)
            spo2_window.append(spo2)
        return True
    except Exception:
        return False

def update_last_row_with_anomalies(anomaly_scores):
    try:
        with open(CSV_FILE, "r") as f:
            rows = list(csv.reader(f))
        if len(rows) < 2:
            return
        last = rows[-1]
        last = last[:8] + [str(anomaly_scores.get(a, "")) for a in ANOMALIES]
        rows[-1] = last
        with open(CSV_FILE, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerows(rows)
    except Exception as e:
        print("Failed to update last row with anomalies:", e)

# =============================================================
# TIME SYNC
# =============================================================
async def send_time_sync(client):
    ts = int(time.time())
    cmd = f"TIME={ts}\n"
    try:
        await client.write_gatt_char(CMD_CHAR_UUID, cmd.encode(), response=False)
        print("Time sync sent:", ts)
    except Exception as e:
        print("Time sync failed:", e)

async def send_anomaly_command(client, code, value):
    try:
        cmd = f"{code}={int(value)}\n".encode()
        await client.write_gatt_char(CMD_CHAR_UUID, cmd, response=False)
        await asyncio.sleep(0.02)
    except Exception as e:
        print(f"BLE write failed for {code}={value}:", e)

# =============================================================
# BLE LOGIC
# =============================================================
async def run_ble():
    global last_packet, minute_counter, anomaly_state

    print("Scanning for", DEVICE_NAME)
    dev = await BleakScanner.find_device_by_filter(lambda d, ad: d.name == DEVICE_NAME)
    if not dev:
        print("Device not found")
        return

    client = BleakClient(dev)
    try:
        await client.connect(timeout=10)
        print("Connected to", DEVICE_NAME)
        try:
            await client.request_mtu(200)
        except Exception:
            pass

        def notif_handler(sender, data):
            try:
                txt = data.decode("utf-8", errors="ignore").strip()
            except:
                txt = ""
            if txt:
                globals()["last_packet"] = txt

        try:
            await client.start_notify(DATA_CHAR_UUID, notif_handler)
        except Exception as e:
            print("Failed to start DATA notify:", e)
            print("➡ Remove SmartWatchBLE from Windows Bluetooth settings, reboot, re-run.")
            return

        try:
            await client.start_notify(CMD_CHAR_UUID, notif_handler)
        except Exception:
            pass

        print("Notification handler registered.")

        # SEND TIME SYNC AFTER NOTIFICATION 
        try:
            await send_time_sync(client)
        except Exception as e:
            print("Time sync error (ignored):", e)

        start = time.time()
        minute_counter = 0

        while True:
            # Read last BLE packet if available
            if last_packet:
                pkt = last_packet
                last_packet = None
                parse_packet(pkt)

            # Once per INTERVAL seconds → aggregate, save, send
            if time.time() - start >= INTERVAL:
                minute_counter += 1

                mean_acc  = float(np.mean(acc_vals)) if acc_vals else 0
                mean_gyro = float(np.mean(gyro_vals)) if gyro_vals else 0
                mean_mag  = float(np.mean(mag_vals)) if mag_vals else 0
                mean_temp = float(np.mean(temps)) if temps else 0
                mean_hr   = float(np.mean([h for h in hrs if h > 30])) if hrs else 0
                mean_spo  = float(np.mean([s for s in spo2s if s > 50])) if spo2s else 0

                imu_var = compute_variance(acc_vals)
                hr_std = float(np.std([h for h in hrs if h > 30])) if hrs else 0
                not_worn = (mean_hr < 30 or mean_spo < 50)
                sleep_stage = classify_sleep(mean_hr, hr_std, imu_var, not_worn)

                timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                with open(CSV_FILE, "a", newline="") as f:
                    writer = csv.writer(f)
                    writer.writerow([
                        timestamp,
                        f"{mean_acc:.3f}", f"{mean_gyro:.3f}", f"{mean_mag:.3f}",
                        f"{mean_temp:.2f}",
                        f"{mean_hr:.2f}", f"{mean_spo:.2f}",
                        sleep_stage,
                        *["" for _ in ANOMALIES]
                    ])
                print(f"[{timestamp}] Saved — Sleep: {sleep_stage}")

                # -------------------------------------------------
                # BACKEND PAYLOAD PREP
                # -------------------------------------------------
                risk_score_for_backend = 0
                anomaly_scores_for_backend = {}

                # --- ANOMALY CHECK EVERY 10th ENTRY ---
                if minute_counter % 10 == 0 and not not_worn:
                    last10 = load_last_10_rows()
                    if last10:
                        scores = disease_model(last10)
                        fake = fake_scores(scores)
                        update_last_row_with_anomalies(fake)

                        # For backend: use full scores 0–100
                        anomaly_scores_for_backend = scores

                        # riskScore = max anomaly score
                        numeric_scores = [
                            v for v in scores.values()
                            if isinstance(v, int)
                        ]
                        if numeric_scores:
                            risk_score_for_backend = max(numeric_scores)

                        # 🔔 BLE side: send on-watch alerts for high anomaly scores
                        for name, score in scores.items():
                            if score == "" or not isinstance(score, int):
                                continue
                            code = ANOMALY_CODES.get(name)
                            if not code:
                                continue
                            current_state = anomaly_state.get(name, False)
                            triggered = score >= 50
                            if triggered and not current_state:
                                await send_anomaly_command(client, code, 1)
                                anomaly_state[name] = True
                                print(f"Sent {code}=1 (score {score})")
                            elif (not triggered) and current_state:
                                await send_anomaly_command(client, code, 0)
                                anomaly_state[name] = False
                                print(f"Sent {code}=0 (score {score})")

                # ✅ ACTUAL SEND TO BACKEND (once per minute)
                send_to_backend(
                    mean_hr,
                    mean_spo,
                    mean_temp,
                    risk_score_for_backend,
                    anomaly_scores=anomaly_scores_for_backend
                )

                # Clear buffers for next minute
                acc_vals.clear(); gyro_vals.clear(); mag_vals.clear()
                temps.clear(); hrs.clear(); spo2s.clear()
                start = time.time()

            await asyncio.sleep(0.05)

    finally:
        try:
            await client.disconnect()
        except:
            pass

if __name__ == "__main__":
    try:
        asyncio.run(run_ble())
    finally:
        sio.disconnect()
        print("🔌 Disconnected from backend")
