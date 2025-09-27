#!/usr/bin/env python3
"""
Simplified authentication for testing multi-tenant isolation
"""

import hashlib
import os
import logging
from typing import Dict, Optional

import libsql_experimental as libsql
from dotenv import load_dotenv
from fastapi import HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

load_dotenv()

logger = logging.getLogger(__name__)

security = HTTPBearer()


class SimpleAuthManager:
    """Simple authentication manager for testing"""

    def __init__(self):
        self.db_url = os.getenv("DATABASE_URL")
        self.db_token = os.getenv("DATABASE_AUTH_TOKEN")

    async def validate_api_key(self, api_key: str) -> Optional[Dict]:
        """Validate API key against database"""
        try:
            # Hash the API key
            key_hash = hashlib.sha256(api_key.encode()).hexdigest()

            # Query the database
            conn = libsql.connect(
                database=self.db_url,
                auth_token=self.db_token
            )
            cursor = conn.cursor()

            # Check users table
            cursor.execute("""
                SELECT id, email, name
                FROM users
                WHERE api_key_hash = ? AND is_active = 1
            """, (key_hash,))

            row = cursor.fetchone()
            if row:
                user_data = {
                    "user_id": row[0],
                    "email": row[1],
                    "name": row[2]
                }
                logger.info(f"Authenticated user: {user_data['email']}")
                return user_data

            logger.warning(f"Invalid API key: hash={key_hash[:8]}...")
            return None

        except Exception as e:
            logger.error(f"Auth validation error: {e}")
            return None


# Global instance
auth_manager = SimpleAuthManager()


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Security(security)
) -> str:
    """Get current user ID from API key"""
    api_key = credentials.credentials

    user_data = await auth_manager.validate_api_key(api_key)
    if not user_data:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return user_data["user_id"]