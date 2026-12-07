"""Tests never touch your real Postgres/Redis, even if backend/.env has DATABASE_URL / REDIS_URL.
(An empty value set here wins over .env.) To test against Postgres on purpose use TEST_DATABASE_URL."""
import os

os.environ["DATABASE_URL"] = ""
os.environ["REDIS_URL"] = ""
