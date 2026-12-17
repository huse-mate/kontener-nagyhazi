import os
import signal
import socket
import sys
import time
from concurrent.futures import ThreadPoolExecutor

VERSION = "1.0"
MESSAGE = "Hello from Python!"
HOSTNAME = socket.gethostname()


def count_primes(seconds):
    """Count primes by trial division until `seconds` have passed."""
    end = time.time() + seconds
    n, found = 2, 0
    while time.time() < end:
        if all(n % d for d in range(2, int(n ** 0.5) + 1)):
            found += 1
        n += 1
    return found


def run_server():
    from flask import Flask, jsonify, request

    app = Flask(__name__)

    @app.get("/api/message")
    def message():
        return jsonify(message=MESSAGE, application="Kubernetes homework")

    @app.get("/api/info")
    def info():
        return jsonify(hostname=HOSTNAME, version=VERSION)

    @app.get("/api/compute")
    def compute():
        seconds = min(max(request.args.get("seconds", 5, type=float), 0), 15)
        start = time.time()
        result = count_primes(seconds)
        return jsonify(hostname=HOSTNAME,
                       execution_time=round(time.time() - start, 2),
                       calculation="prime numbers",
                       result=result)

    @app.get("/health")
    def health():
        return jsonify(status="ok")

    app.run(host="0.0.0.0", port=5000, threaded=True)


def run_load_generator():
    import requests

    url = os.environ["BACKEND_URL"].rstrip("/") + "/api/compute"
    interval = float(os.environ["REQUEST_INTERVAL"])
    duration = float(os.environ["COMPUTE_DURATION"])
    concurrency = int(os.environ["CONCURRENT_REQUESTS"])
    print(f"load-generator: url={url} interval={interval}s "
          f"duration={duration}s concurrency={concurrency}", flush=True)

    def call(_):
        try:
            r = requests.get(url, params={"seconds": duration}, timeout=duration + 30)
            d = r.json()
            return f"{r.status_code} {d['hostname']} {d['execution_time']}s"
        except Exception as e:
            return f"ERROR {e}"

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        while True:
            for line in pool.map(call, range(concurrency)):
                print(line, flush=True)
            time.sleep(interval)


if __name__ == "__main__":
    # As PID 1 in a container Python ignores SIGTERM by default; exit cleanly instead.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    mode = os.environ.get("APP_MODE", "server")
    if mode == "server":
        run_server()
    elif mode == "load-generator":
        run_load_generator()
    else:
        raise SystemExit(f"unknown APP_MODE: {mode}")
