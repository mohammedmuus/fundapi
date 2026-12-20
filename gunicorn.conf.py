"""Gunicorn settings. Gunicorn loads this file by itself from the working directory.

The bind address is given in the Dockerfile CMD, so this file holds only tuning.
"""

import os

# Worker processes. A common starting point is (2 x CPU cores) + 1.
workers = int(os.environ.get("GUNICORN_WORKERS", "3"))

# Kill a worker stuck on one request for longer than this many seconds.
timeout = int(os.environ.get("GUNICORN_TIMEOUT", "30"))
graceful_timeout = 30

# Restart each worker after about 1000 requests, so slow memory leaks never build up.
max_requests = 1000
max_requests_jitter = 100

# Send access and error logs to the console, where Docker and systemd collect them.
accesslog = "-"
errorlog = "-"


# Gunicorn 27 opens a control socket in the user's home folder. The app user has no
# home folder and we do not use that interface, so it is switched off.
control_socket_disable = True


def on_starting(server):
    """Empty the metrics folder at start, so old numbers from a previous run are dropped."""
    folder = os.environ.get("PROMETHEUS_MULTIPROC_DIR")
    if folder:
        os.makedirs(folder, exist_ok=True)
        for name in os.listdir(folder):
            os.remove(os.path.join(folder, name))


def child_exit(server, worker):
    """Tell the metrics library that a worker has stopped, so its gauges are dropped."""
    if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
        from prometheus_client import multiprocess

        multiprocess.mark_process_dead(worker.pid)
