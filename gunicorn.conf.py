import os

bind = f"0.0.0.0:{os.environ.get('PORT', '5000')}"
workers = 1
timeout = 120
preload_app = False
max_requests = 300
max_requests_jitter = 50
