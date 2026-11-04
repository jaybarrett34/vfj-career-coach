"""Vercel / uvicorn entrypoint: `uvicorn main:app` (service entrypoint "main:app")."""

from app.main import app  # noqa: F401
