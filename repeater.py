import glob
import os
import statistics
import time
from threading import Event, Thread

from icmplib import ping

try:
    import keyboard
except Exception:
    keyboard = None

import json

DEFAULT_NODES = {}

def load_nodes():
    try:
        with open("repeater_config.json", "r") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("repeater_config.json must be an object")
        for cfg in data.values():
            if not (isinstance(cfg, (list, tuple)) and len(cfg) == 3 and isinstance(cfg[0], str) and cfg[0].strip()):
                raise ValueError("each node must be [ip, sensitivity, ceiling]")
            for num in (cfg[1], cfg[2]):
                if isinstance(num, bool) or not isinstance(num, (int, float)):
                    raise ValueError("sensitivity and ceiling must be finite numbers")
                try:
                    fnum = float(num)
                except OverflowError:
                    raise ValueError("sensitivity and ceiling must be finite numbers")
                if fnum != fnum or fnum in (float("inf"), float("-inf")):
                    raise ValueError("sensitivity and ceiling must be finite numbers")
            if float(cfg[1]) <= 0 or float(cfg[2]) <= 0:
                raise ValueError("sensitivity and ceiling must be positive")
        return data
    except Exception:
        return DEFAULT_NODES

NODES = load_nodes()

WINDOW_SIZE = 20
WARMUP_WINDOWS = 45
PING_TIMEOUT = 0.35
PING_INTERVAL = 0.20
COOLDOWN_SECONDS = 15
WARN_MIN_INTERVAL = 10.0
REQUIRED_SPIKES = 3
MIN_BASELINE = 0.15

STOP_EVENT = Event()


def cleanup():
    print("\n[SYSTEM] Perimeter disarmed.")


def voice_trigger():
    print("\n[VOICE] Jarvis: Standing by. Perimeter is active.")


def register_hotkeys():
    if keyboard is None:
        print("[WARN] keyboard module unavailable; F12 hotkey disabled.")
        return
    try:
        keyboard.add_hotkey("f12", voice_trigger)
    except Exception as exc:
        print(f"[WARN] Could not register F12 hotkey: {exc}")


def monitor_mesh(name, ip, sensitivity, ceiling):
    history = []
    baseline = MIN_BASELINE
    warmup = 0
    spike_streak = 0
    last_alert = 0.0
    last_warn = 0.0
    suppressed_warns = 0

    while not STOP_EVENT.is_set():
        try:
            host = ping(ip, count=1, interval=PING_INTERVAL, timeout=PING_TIMEOUT)
            if host.is_alive and host.avg_rtt is not None:
                history.append(host.avg_rtt)
                if len(history) > WINDOW_SIZE:
                    history.pop(0)

                if len(history) >= 8:
                    jitter = statistics.pstdev(history)

                    if warmup < WARMUP_WINDOWS:
                        baseline = max(baseline, jitter)
                        warmup += 1
                    else:
                        # Slow adaptation makes baseline robust without freezing forever.
                        baseline = max(MIN_BASELINE, (baseline * 0.985) + (jitter * 0.015))
                        threshold = baseline * sensitivity
                        is_spike = threshold < jitter < ceiling
                        spike_streak = spike_streak + 1 if is_spike else 0

                        now = time.time()
                        if (
                            spike_streak >= REQUIRED_SPIKES
                            and (now - last_alert) > COOLDOWN_SECONDS
                        ):
                            print(
                                f"[{time.strftime('%H:%M:%S')}] ALERT near {name} "
                                f"(jitter={jitter:.3f}ms baseline={baseline:.3f}ms threshold={threshold:.3f}ms)"
                            )
                            last_alert = now
                            spike_streak = 0
        except Exception as exc:
            # Rate-limit warnings like alerts are rate-limited: a node whose
            # ping raises every iteration (unresolvable name, lost socket
            # permission) otherwise floods the console ~12x/second forever.
            # The first failure always prints immediately.
            now = time.time()
            if now - last_warn >= WARN_MIN_INTERVAL:
                note = f" (+{suppressed_warns} suppressed)" if suppressed_warns else ""
                print(f"[WARN] {name} ping error: {exc}{note}")
                last_warn = now
                suppressed_warns = 0
            else:
                suppressed_warns += 1

        time.sleep(0.08)


def main():
    if not NODES:
        print("No nodes configured in repeater_config.json.")
        return
    print("--- JARVIS MESH ACTIVE ---")
    print("F12 voice status | Ctrl+C to stop")
    register_hotkeys()

    threads = []
    for name, cfg in NODES.items():
        thread = Thread(
            target=monitor_mesh,
            args=(name, cfg[0], cfg[1], cfg[2]),
            daemon=True,
        )
        thread.start()
        threads.append(thread)

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        STOP_EVENT.set()
        cleanup()


if __name__ == "__main__":
    main()
