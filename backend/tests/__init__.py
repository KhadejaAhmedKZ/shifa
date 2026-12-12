import os

# Tests run as local development: generated JWT secret, no real API keys needed.
os.environ.setdefault("ENV", "development")
os.environ.setdefault("BREACH_CHECK", "false")  # test_signin mocks the breach service
os.environ.setdefault("RATE_LIMITS_ENABLED", "false")  # test_limits turns them on for its own checks
