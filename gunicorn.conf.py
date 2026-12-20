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
