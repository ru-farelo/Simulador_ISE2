import os

# Settings require an API key at import time; tests never hit the real API.
os.environ.setdefault("ANTHROPIC_API_KEY", "test-key-not-used")
