import os


# Pytest loads this file before the tests. These values
# replace the ones in .env, so tests never use the real
# database or the real secret key.
os.environ["MONGODB_URL"] = "mongodb://localhost:27017"
os.environ["DATABASE_NAME"] = "fleetpulse_test"
os.environ["JWT_SECRET_KEY"] = (
    "dummy-secret-key-for-automated-tests-only"
)