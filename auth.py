"""Simple Basic Auth dependency for FastAPI."""
import os
import secrets
from fastapi import HTTPException, status, Depends
from fastapi.security import HTTPBasic, HTTPBasicCredentials

security = HTTPBasic()

def require_admin(credentials: HTTPBasicCredentials = Depends(security)):
    """Check Basic Auth password against env ADMIN_PASSWORD or fallback 'kololok10'."""
    expected = os.environ.get("ADMIN_PASSWORD", "kololok10")
    correct = secrets.compare_digest(credentials.password, expected)
    if not correct:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Basic"},
        )
    return credentials.username
