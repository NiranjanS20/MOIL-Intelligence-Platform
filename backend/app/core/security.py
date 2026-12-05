import jwt
import datetime
from fastapi import HTTPException, Security
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from app.core.config import settings

security = HTTPBearer(auto_error=False)


def verify_jwt(credentials: HTTPAuthorizationCredentials = Security(security)):
    if not credentials:
        raise HTTPException(status_code=401, detail="No authorization token provided")
    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.JWT_SECRET,
            algorithms=[settings.JWT_ALGORITHM]
        )
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token has expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")


def generate_demo_token(role: str, name: str, assigned_mine_id: str = None) -> str:
    """Generate a signed JWT for demo purposes."""
    now = datetime.datetime.now(datetime.timezone.utc)
    payload = {
        "sub": name.lower().replace(" ", "_"),
        "name": name,
        "role": role,
        "iat": now,
        "exp": now + datetime.timedelta(hours=settings.JWT_EXPIRE_HOURS),
    }
    if role == "site_manager":
        payload["assigned_mine_id"] = assigned_mine_id or "dongri-buzurg"
    elif assigned_mine_id:
        payload["assigned_mine_id"] = assigned_mine_id
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)
