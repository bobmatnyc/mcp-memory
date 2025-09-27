#!/usr/bin/env python3
"""
Authentication and Authorization Module
Handles API key validation, JWT tokens, rate limiting, and usage tracking
"""

import asyncio
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

import jwt
from dotenv import load_dotenv
from fastapi import HTTPException, Request, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

try:
    import redis
    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False

try:
    import bcrypt
    BCRYPT_AVAILABLE = True
except ImportError:
    BCRYPT_AVAILABLE = False
    # Fallback to hashlib if bcrypt not available
    import hashlib

# Load environment
load_dotenv()

# Configuration
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", secrets.token_urlsafe(32))
JWT_ALGORITHM = "HS256"
JWT_EXPIRATION_HOURS = int(os.getenv("JWT_EXPIRATION_HOURS", "24"))

# Rate limiting defaults
DEFAULT_RATE_LIMITS = {
    "free": {
        "per_minute": 20,
        "per_hour": 600,
        "per_day": 1000,
        "max_entities": 100,
        "max_memories": 1000,
        "max_tokens_per_day": 10000
    },
    "pro": {
        "per_minute": 60,
        "per_hour": 2000,
        "per_day": 10000,
        "max_entities": 1000,
        "max_memories": 10000,
        "max_tokens_per_day": 100000
    },
    "enterprise": {
        "per_minute": 300,
        "per_hour": 10000,
        "per_day": 100000,
        "max_entities": -1,  # Unlimited
        "max_memories": -1,
        "max_tokens_per_day": -1
    }
}

# Setup logging
logger = logging.getLogger(__name__)

# Security
security = HTTPBearer()


class AuthenticationError(Exception):
    """Raised when authentication fails"""
    pass


class RateLimitExceeded(Exception):
    """Raised when rate limit is exceeded"""
    def __init__(self, message: str, retry_after: int = 60):
        super().__init__(message)
        self.retry_after = retry_after


class ApiKeyManager:
    """Manages API key generation, validation, and storage"""

    def __init__(self, database_connection=None, redis_client=None):
        self.db = database_connection
        self.redis = redis_client
        self._cache = {}  # Simple in-memory cache for API keys

    @staticmethod
    def generate_api_key(environment: str = "live") -> str:
        """Generate a new API key"""
        random_part = secrets.token_urlsafe(32)
        return f"sk_{environment}_{random_part}"

    @staticmethod
    def hash_api_key(api_key: str) -> str:
        """Hash an API key for storage"""
        if BCRYPT_AVAILABLE:
            return bcrypt.hashpw(api_key.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
        else:
            # Fallback to SHA-256
            return hashlib.sha256(api_key.encode("utf-8")).hexdigest()

    @staticmethod
    def verify_api_key(api_key: str, hashed: str) -> bool:
        """Verify an API key against its hash"""
        if BCRYPT_AVAILABLE:
            return bcrypt.checkpw(api_key.encode("utf-8"), hashed.encode("utf-8"))
        else:
            # Fallback to SHA-256
            return hashlib.sha256(api_key.encode("utf-8")).hexdigest() == hashed

    async def validate_api_key(self, api_key: str) -> Optional[Dict[str, any]]:
        """Validate an API key and return user information"""
        # Check cache first
        if api_key in self._cache:
            cached = self._cache[api_key]
            if cached["expires"] > time.time():
                return cached["data"]
            else:
                del self._cache[api_key]

        # Check Redis if available
        if self.redis and REDIS_AVAILABLE:
            try:
                cached = await self.redis.get(f"api_key:{api_key}")
                if cached:
                    data = json.loads(cached)
                    self._cache[api_key] = {
                        "data": data,
                        "expires": time.time() + 300  # 5 minute cache
                    }
                    return data
            except Exception as e:
                logger.warning(f"Redis cache error: {e}")

        # Check database
        if self.db:
            try:
                # This would be an actual database query
                # For now, using a placeholder implementation
                cursor = self.db.cursor()
                cursor.execute("""
                    SELECT ak.*, u.*
                    FROM api_keys ak
                    JOIN users u ON ak.user_id = u.id
                    WHERE ak.is_active = 1 AND u.is_active = 1
                    AND (ak.expires_at IS NULL OR ak.expires_at > CURRENT_TIMESTAMP)
                """)

                for row in cursor.fetchall():
                    if self.verify_api_key(api_key, row["key_hash"]):
                        # Update last_used timestamp
                        cursor.execute(
                            "UPDATE api_keys SET last_used_at = ? WHERE id = ?",
                            [datetime.utcnow(), row["id"]]
                        )

                        user_data = {
                            "user_id": row["user_id"],
                            "email": row["email"],
                            "name": row["name"],
                            "organization": row["organization"],
                            "tier": row.get("tier", "free"),
                            "permissions": json.loads(row.get("permissions", '["read", "write"]')),
                            "rate_limits": {
                                "per_minute": row.get("rate_limit_per_minute", 60),
                                "per_day": row.get("rate_limit_per_day", 10000)
                            }
                        }

                        # Cache the result
                        self._cache[api_key] = {
                            "data": user_data,
                            "expires": time.time() + 300
                        }

                        # Store in Redis if available
                        if self.redis and REDIS_AVAILABLE:
                            try:
                                await self.redis.setex(
                                    f"api_key:{api_key}",
                                    300,
                                    json.dumps(user_data)
                                )
                            except:
                                pass

                        return user_data
            except Exception as e:
                logger.error(f"Database error validating API key: {e}")

        return None

    async def create_api_key(
        self,
        user_id: str,
        name: Optional[str] = None,
        permissions: Optional[List[str]] = None,
        expires_in_days: Optional[int] = None
    ) -> str:
        """Create a new API key for a user"""
        api_key = self.generate_api_key()
        key_hash = self.hash_api_key(api_key)

        expires_at = None
        if expires_in_days:
            expires_at = datetime.utcnow() + timedelta(days=expires_in_days)

        if self.db:
            cursor = self.db.cursor()
            cursor.execute("""
                INSERT INTO api_keys (id, user_id, key_hash, name, permissions, expires_at)
                VALUES (?, ?, ?, ?, ?, ?)
            """, [
                secrets.token_urlsafe(16),
                user_id,
                key_hash,
                name or "API Key",
                json.dumps(permissions or ["read", "write"]),
                expires_at
            ])
            self.db.commit()

        return api_key

    async def revoke_api_key(self, api_key: str) -> bool:
        """Revoke an API key"""
        # Clear from cache
        if api_key in self._cache:
            del self._cache[api_key]

        # Clear from Redis
        if self.redis and REDIS_AVAILABLE:
            try:
                await self.redis.delete(f"api_key:{api_key}")
            except:
                pass

        # Update database
        if self.db:
            # Need to hash and find the key first
            # This is simplified - in production would need proper lookup
            cursor = self.db.cursor()
            cursor.execute(
                "UPDATE api_keys SET is_active = 0 WHERE key_hash = ?",
                [self.hash_api_key(api_key)]
            )
            self.db.commit()
            return cursor.rowcount > 0

        return False


class RateLimiter:
    """Handles rate limiting per user"""

    def __init__(self, redis_client=None, database_connection=None):
        self.redis = redis_client
        self.db = database_connection
        self._local_counters = {}  # Fallback to in-memory if Redis not available

    async def check_rate_limit(
        self,
        user_id: str,
        tier: str = "free",
        custom_limits: Optional[Dict[str, int]] = None
    ) -> Tuple[bool, Optional[int]]:
        """
        Check if user has exceeded rate limits
        Returns (is_allowed, retry_after_seconds)
        """
        limits = custom_limits or DEFAULT_RATE_LIMITS.get(tier, DEFAULT_RATE_LIMITS["free"])

        now = datetime.utcnow()
        current_minute = now.strftime("%Y%m%d%H%M")
        current_hour = now.strftime("%Y%m%d%H")
        current_day = now.strftime("%Y%m%d")

        if self.redis and REDIS_AVAILABLE:
            try:
                # Use Redis for distributed rate limiting
                pipe = self.redis.pipeline()

                # Minute limit
                minute_key = f"rate:{user_id}:minute:{current_minute}"
                pipe.incr(minute_key)
                pipe.expire(minute_key, 60)

                # Hour limit
                hour_key = f"rate:{user_id}:hour:{current_hour}"
                pipe.incr(hour_key)
                pipe.expire(hour_key, 3600)

                # Day limit
                day_key = f"rate:{user_id}:day:{current_day}"
                pipe.incr(day_key)
                pipe.expire(day_key, 86400)

                results = await pipe.execute()

                minute_count = results[0]
                hour_count = results[2]
                day_count = results[4]

                # Check limits
                if minute_count > limits["per_minute"]:
                    return False, 60 - now.second
                if hour_count > limits["per_hour"]:
                    return False, 3600 - (now.minute * 60 + now.second)
                if day_count > limits["per_day"]:
                    return False, 86400 - (now.hour * 3600 + now.minute * 60 + now.second)

                return True, None

            except Exception as e:
                logger.warning(f"Redis rate limiting error: {e}")
                # Fall through to local counter

        # Fallback to local in-memory rate limiting
        if user_id not in self._local_counters:
            self._local_counters[user_id] = {
                "minute": {"count": 0, "window": current_minute},
                "hour": {"count": 0, "window": current_hour},
                "day": {"count": 0, "window": current_day}
            }

        counters = self._local_counters[user_id]

        # Reset counters if window changed
        if counters["minute"]["window"] != current_minute:
            counters["minute"] = {"count": 0, "window": current_minute}
        if counters["hour"]["window"] != current_hour:
            counters["hour"] = {"count": 0, "window": current_hour}
        if counters["day"]["window"] != current_day:
            counters["day"] = {"count": 0, "window": current_day}

        # Increment counters
        counters["minute"]["count"] += 1
        counters["hour"]["count"] += 1
        counters["day"]["count"] += 1

        # Check limits
        if counters["minute"]["count"] > limits["per_minute"]:
            return False, 60 - now.second
        if counters["hour"]["count"] > limits["per_hour"]:
            return False, 3600 - (now.minute * 60 + now.second)
        if counters["day"]["count"] > limits["per_day"]:
            return False, 86400 - (now.hour * 3600 + now.minute * 60 + now.second)

        return True, None

    async def get_remaining_quota(
        self,
        user_id: str,
        tier: str = "free"
    ) -> Dict[str, int]:
        """Get remaining quota for the user"""
        limits = DEFAULT_RATE_LIMITS.get(tier, DEFAULT_RATE_LIMITS["free"])

        now = datetime.utcnow()
        current_minute = now.strftime("%Y%m%d%H%M")
        current_hour = now.strftime("%Y%m%d%H")
        current_day = now.strftime("%Y%m%d")

        if self.redis and REDIS_AVAILABLE:
            try:
                minute_count = int(await self.redis.get(f"rate:{user_id}:minute:{current_minute}") or 0)
                hour_count = int(await self.redis.get(f"rate:{user_id}:hour:{current_hour}") or 0)
                day_count = int(await self.redis.get(f"rate:{user_id}:day:{current_day}") or 0)
            except:
                minute_count = hour_count = day_count = 0
        else:
            # Use local counters
            if user_id in self._local_counters:
                counters = self._local_counters[user_id]
                minute_count = counters["minute"]["count"] if counters["minute"]["window"] == current_minute else 0
                hour_count = counters["hour"]["count"] if counters["hour"]["window"] == current_hour else 0
                day_count = counters["day"]["count"] if counters["day"]["window"] == current_day else 0
            else:
                minute_count = hour_count = day_count = 0

        return {
            "per_minute_remaining": max(0, limits["per_minute"] - minute_count),
            "per_hour_remaining": max(0, limits["per_hour"] - hour_count),
            "per_day_remaining": max(0, limits["per_day"] - day_count)
        }


class JWTManager:
    """Handles JWT token generation and validation"""

    @staticmethod
    def create_access_token(
        user_id: str,
        email: str,
        permissions: List[str] = None,
        expires_delta: Optional[timedelta] = None
    ) -> str:
        """Create a JWT access token"""
        if expires_delta:
            expire = datetime.utcnow() + expires_delta
        else:
            expire = datetime.utcnow() + timedelta(hours=JWT_EXPIRATION_HOURS)

        claims = {
            "sub": user_id,
            "email": email,
            "permissions": permissions or ["read", "write"],
            "exp": expire,
            "iat": datetime.utcnow(),
            "type": "access"
        }

        return jwt.encode(claims, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)

    @staticmethod
    def create_refresh_token(user_id: str) -> str:
        """Create a JWT refresh token"""
        expire = datetime.utcnow() + timedelta(days=30)

        claims = {
            "sub": user_id,
            "exp": expire,
            "iat": datetime.utcnow(),
            "type": "refresh"
        }

        return jwt.encode(claims, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)

    @staticmethod
    def verify_token(token: str) -> Optional[Dict[str, any]]:
        """Verify and decode a JWT token"""
        try:
            payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
            return payload
        except jwt.ExpiredSignatureError:
            raise AuthenticationError("Token has expired")
        except (jwt.DecodeError, jwt.InvalidTokenError, Exception) as e:
            raise AuthenticationError(f"Invalid token: {e}")


# Global instances (will be initialized by FastAPI app)
api_key_manager = ApiKeyManager()
rate_limiter = RateLimiter()
jwt_manager = JWTManager()


async def authenticate_request(
    credentials: HTTPAuthorizationCredentials = Security(security)
) -> str:
    """
    Authenticate a request using Bearer token (API key or JWT)
    Returns user_id if authenticated
    """
    token = credentials.credentials

    # Check if it's an API key (starts with sk_ or test- for testing)
    if token.startswith("sk_") or token.startswith("test-"):
        user_data = await api_key_manager.validate_api_key(token)
        if not user_data:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid API key",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return user_data["user_id"]

    # Otherwise try to validate as JWT
    try:
        payload = jwt_manager.verify_token(token)
        if payload.get("type") != "access":
            raise AuthenticationError("Invalid token type")
        return payload["sub"]
    except AuthenticationError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(e),
            headers={"WWW-Authenticate": "Bearer"},
        )


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Security(security),
    request: Request = None
) -> str:
    """
    Get current user from request
    Also checks rate limits
    """
    user_id = await authenticate_request(credentials)

    # Check rate limits
    token = credentials.credentials
    tier = "free"  # Default tier

    # Get user tier from API key data if available
    if token.startswith("sk_") or token.startswith("test-"):
        user_data = await api_key_manager.validate_api_key(token)
        if user_data:
            tier = user_data.get("tier", "free")

    # Check rate limit
    is_allowed, retry_after = await rate_limiter.check_rate_limit(user_id, tier)

    if not is_allowed:
        raise RateLimitExceeded(
            f"Rate limit exceeded. Please retry after {retry_after} seconds",
            retry_after=retry_after
        )

    return user_id


async def track_usage(
    user_id: str,
    method: str,
    endpoint: str,
    details: Dict[str, any] = None,
    database_connection = None
):
    """Track API usage for billing and analytics"""
    try:
        if database_connection:
            cursor = database_connection.cursor()
            cursor.execute("""
                INSERT INTO usage_metrics
                (user_id, endpoint, method, tokens_used, response_time_ms, timestamp, metadata)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, [
                user_id,
                endpoint,
                method,
                details.get("tokens_used", 0) if details else 0,
                details.get("response_time_ms", 0) if details else 0,
                datetime.utcnow(),
                json.dumps(details) if details else None
            ])
            database_connection.commit()
    except Exception as e:
        logger.error(f"Failed to track usage: {e}")


async def check_permissions(
    user_id: str,
    required_permissions: List[str],
    credentials: HTTPAuthorizationCredentials = Security(security)
) -> bool:
    """Check if user has required permissions"""
    token = credentials.credentials

    if token.startswith("sk_"):
        user_data = await api_key_manager.validate_api_key(token)
        if user_data:
            user_permissions = set(user_data.get("permissions", []))
            return all(perm in user_permissions for perm in required_permissions)
    else:
        # JWT token
        try:
            payload = jwt_manager.verify_token(token)
            user_permissions = set(payload.get("permissions", []))
            return all(perm in user_permissions for perm in required_permissions)
        except:
            pass

    return False


def require_permissions(*permissions):
    """Decorator to require specific permissions for an endpoint"""
    def decorator(func):
        async def wrapper(*args, **kwargs):
            # Extract credentials from kwargs
            credentials = kwargs.get("credentials")
            user_id = kwargs.get("user_id")

            if not credentials or not user_id:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Authentication required"
                )

            has_permissions = await check_permissions(user_id, list(permissions), credentials)

            if not has_permissions:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Missing required permissions: {permissions}"
                )

            return await func(*args, **kwargs)

        return wrapper
    return decorator