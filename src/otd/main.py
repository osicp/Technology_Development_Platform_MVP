"""ASGI entry point: `uvicorn otd.main:app --env-file .env`."""
import os

from otd.app import create_app
from otd.config import Settings

app = create_app(Settings.from_env(os.environ))
