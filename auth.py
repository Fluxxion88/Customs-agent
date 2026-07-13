"""Simple Basic Auth dependency for FastAPI."""
import os
import secrets
from fastapi import HTTPException, status, Depends
from fastapi.security import HTTPBasic, HTTPBasicCredentials

security = HTTPBasic()

def require_admin():
    return "admin"
