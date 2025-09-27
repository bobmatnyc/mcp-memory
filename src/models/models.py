#!/usr/bin/env python3
"""
Shared data models for EVA Memory Gateway
Provides consistent data structures across MCP and REST interfaces
"""

import hashlib
import json
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional, Union


class EntityType(Enum):
    """Valid entity types"""
    PERSON = "person"
    ORGANIZATION = "organization"
    PROJECT = "project"
    CONCEPT = "concept"
    LOCATION = "location"
    EVENT = "event"


class PersonType(Enum):
    """Person type classifications"""
    ME = "me"  # The privileged user (Bob/Masa)
    FAMILY = "family"
    FRIEND = "friend"
    COLLEAGUE = "colleague"
    CLIENT = "client"
    OTHER = "other"


class MemoryType(Enum):
    """Memory classification types"""
    # 3-tier memory system (EVA core)
    SYSTEM = "SYSTEM"        # Immutable system principles
    LEARNED = "LEARNED"      # Patterns learned from feedback
    MEMORY = "MEMORY"        # General interaction memories

    # Standard memory types
    BIOGRAPHICAL = "biographical"
    PROFESSIONAL = "professional"
    PERSONAL = "personal"
    TECHNICAL = "technical"
    PROJECT = "project"
    INTERACTION = "interaction"
    PREFERENCE = "preference"


@dataclass
class User:
    """User model for multi-tenant support"""
    id: str = ""
    email: str = ""
    name: Optional[str] = None
    organization: Optional[str] = None
    api_key: Optional[str] = None  # Will be hashed when stored
    oauth_provider: Optional[str] = None
    oauth_id: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    is_active: bool = True
    metadata: Optional[str] = None  # JSON string

    def __post_init__(self):
        """Initialize default values"""
        if not self.id:
            self.id = str(uuid.uuid4())
        if not self.created_at:
            self.created_at = datetime.now().isoformat()
        if not self.updated_at:
            self.updated_at = datetime.now().isoformat()

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization"""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'User':
        """Create user from dictionary"""
        return cls(**data)

    def get_metadata_dict(self) -> Dict[str, Any]:
        """Parse metadata JSON string to dictionary"""
        if not self.metadata:
            return {}
        try:
            return json.loads(self.metadata)
        except (json.JSONDecodeError, TypeError):
            return {}


@dataclass
class Entity:
    """Core entity model matching Turso schema"""
    id: Optional[Union[int, str]] = None
    user_id: Optional[str] = None  # For multi-tenant support
    name: str = ""
    entity_type: str = EntityType.PERSON.value
    person_type: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    company: Optional[str] = None
    title: Optional[str] = None
    contact_info: Optional[str] = None
    description: Optional[str] = None
    notes: Optional[str] = None
    tags: Optional[str] = None
    metadata: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    active: bool = True

    def __post_init__(self):
        """Initialize default values"""
        if not self.created_at:
            self.created_at = datetime.now().isoformat()
        if not self.updated_at:
            self.updated_at = datetime.now().isoformat()

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization"""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Entity':
        """Create entity from dictionary"""
        return cls(**data)

    def get_contact_dict(self) -> Dict[str, str]:
        """Parse contact_info JSON string to dictionary"""
        if not self.contact_info:
            return {}
        try:
            return json.loads(self.contact_info)
        except (json.JSONDecodeError, TypeError):
            return {}

    def get_tags_list(self) -> List[str]:
        """Parse tags JSON string to list"""
        if not self.tags:
            return []
        try:
            return json.loads(self.tags)
        except (json.JSONDecodeError, TypeError):
            return []

    def get_metadata_dict(self) -> Dict[str, Any]:
        """Parse metadata JSON string to dictionary"""
        if not self.metadata:
            return {}
        try:
            return json.loads(self.metadata)
        except (json.JSONDecodeError, TypeError):
            return {}


@dataclass
class Memory:
    """Memory model for storing interactions and learned patterns"""
    id: Optional[str] = None
    user_id: Optional[str] = None  # For multi-tenant support
    entity_id: Optional[Union[int, str]] = None
    memory_type: str = MemoryType.INTERACTION.value
    title: str = ""
    content: str = ""
    context: Optional[str] = None  # JSON string
    importance: float = 0.5  # 0.0 to 1.0
    sentiment: Optional[float] = None  # -1.0 to 1.0
    tags: Optional[str] = None  # JSON array
    metadata: Optional[str] = None  # JSON object
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    expires_at: Optional[str] = None
    active: bool = True

    def __post_init__(self):
        """Initialize default values"""
        if not self.id:
            self.id = str(uuid.uuid4())[:12]
        if not self.created_at:
            self.created_at = datetime.now().isoformat()
        if not self.updated_at:
            self.updated_at = datetime.now().isoformat()

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization"""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Memory':
        """Create memory from dictionary"""
        return cls(**data)

    def get_context_dict(self) -> Dict[str, Any]:
        """Parse context JSON string to dictionary"""
        if not self.context:
            return {}
        try:
            return json.loads(self.context)
        except (json.JSONDecodeError, TypeError):
            return {}

    def get_tags_list(self) -> List[str]:
        """Parse tags JSON string to list"""
        if not self.tags:
            return []
        try:
            return json.loads(self.tags)
        except (json.JSONDecodeError, TypeError):
            return []

    def get_metadata_dict(self) -> Dict[str, Any]:
        """Parse metadata JSON string to dictionary"""
        if not self.metadata:
            return {}
        try:
            return json.loads(self.metadata)
        except (json.JSONDecodeError, TypeError):
            return {}


@dataclass
class Interaction:
    """Interaction model for conversation history"""
    id: Optional[str] = None
    user_id: Optional[str] = None  # For multi-tenant support
    entity_id: Optional[Union[int, str]] = None
    user_input: str = ""
    assistant_response: str = ""
    context_memories: Optional[str] = None  # JSON array of memory IDs
    feedback: Optional[str] = None
    sentiment: Optional[float] = None
    tokens_used: Optional[int] = None
    model_used: Optional[str] = None
    created_at: Optional[str] = None
    metadata: Optional[str] = None

    def __post_init__(self):
        """Initialize default values"""
        if not self.id:
            # Create interaction ID from timestamp and content hash
            timestamp = datetime.now().isoformat()
            content_hash = hashlib.md5(f"{timestamp}{self.user_input}".encode()).hexdigest()[:8]
            self.id = f"int_{content_hash}"
        if not self.created_at:
            self.created_at = datetime.now().isoformat()

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization"""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Interaction':
        """Create interaction from dictionary"""
        return cls(**data)

    def get_context_memories_list(self) -> List[str]:
        """Parse context_memories JSON string to list"""
        if not self.context_memories:
            return []
        try:
            return json.loads(self.context_memories)
        except (json.JSONDecodeError, TypeError):
            return []

    def get_metadata_dict(self) -> Dict[str, Any]:
        """Parse metadata JSON string to dictionary"""
        if not self.metadata:
            return {}
        try:
            return json.loads(self.metadata)
        except (json.JSONDecodeError, TypeError):
            return {}


@dataclass
class SearchRequest:
    """Search request model"""
    query: str
    entity_types: Optional[List[str]] = None
    memory_types: Optional[List[str]] = None
    limit: int = 10
    include_inactive: bool = False
    importance_threshold: Optional[float] = None
    date_from: Optional[str] = None
    date_to: Optional[str] = None
    tags: Optional[List[str]] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization"""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'SearchRequest':
        """Create search request from dictionary"""
        return cls(**data)


@dataclass
class SearchResult:
    """Search result model"""
    entities: List[Entity]
    memories: List[Memory]
    interactions: List[Interaction]
    total_results: int
    query_time_ms: float
    suggestions: Optional[List[str]] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization"""
        return {
            "entities": [e.to_dict() for e in self.entities],
            "memories": [m.to_dict() for m in self.memories],
            "interactions": [i.to_dict() for i in self.interactions],
            "total_results": self.total_results,
            "query_time_ms": self.query_time_ms,
            "suggestions": self.suggestions
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'SearchResult':
        """Create search result from dictionary"""
        return cls(
            entities=[Entity.from_dict(e) for e in data.get("entities", [])],
            memories=[Memory.from_dict(m) for m in data.get("memories", [])],
            interactions=[Interaction.from_dict(i) for i in data.get("interactions", [])],
            total_results=data.get("total_results", 0),
            query_time_ms=data.get("query_time_ms", 0.0),
            suggestions=data.get("suggestions")
        )


@dataclass
class MCPToolResult:
    """MCP tool execution result"""
    success: bool
    data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    message: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for MCP response"""
        result = {"success": self.success}
        if self.data:
            result["data"] = self.data
        if self.error:
            result["error"] = self.error
        if self.message:
            result["message"] = self.message
        if self.metadata:
            result["metadata"] = self.metadata
        return result


# Validation functions
def validate_entity_type(entity_type: str) -> str:
    """Validate and return entity type"""
    valid_types = [e.value for e in EntityType]
    if entity_type in valid_types:
        return entity_type
    # Default to person if invalid
    return EntityType.PERSON.value


def validate_person_type(person_type: Optional[str]) -> Optional[str]:
    """Validate and return person type"""
    if person_type is None:
        return None
    valid_types = [p.value for p in PersonType]
    if person_type in valid_types:
        return person_type
    # Default to other if invalid
    return PersonType.OTHER.value


def validate_memory_type(memory_type: str) -> str:
    """Validate and return memory type"""
    valid_types = [m.value for m in MemoryType]
    if memory_type in valid_types:
        return memory_type
    # Default to interaction if invalid
    return MemoryType.INTERACTION.value


def validate_importance(importance: float) -> float:
    """Validate and return importance score"""
    if 0.0 <= importance <= 1.0:
        return importance
    # Clamp to valid range
    return max(0.0, min(1.0, importance))


def validate_sentiment(sentiment: Optional[float]) -> Optional[float]:
    """Validate and return sentiment score"""
    if sentiment is None:
        return None
    if -1.0 <= sentiment <= 1.0:
        return sentiment
    # Clamp to valid range
    return max(-1.0, min(1.0, sentiment))


# Helper functions
def create_privileged_entity() -> Entity:
    """Create the privileged user entity (Bob Matsuoka)"""
    return Entity(
        name="Bob Matsuoka (Masa)",
        entity_type=EntityType.PERSON.value,
        person_type=PersonType.ME.value,
        first_name="Bob",
        last_name="Matsuoka",
        company="Matsuoka & Associates",
        title="Principal Consultant",
        contact_info=json.dumps({
            "email": "bob@matsuoka.net",
            "phone": "primary",
            "linkedin": "bobmatsuoka"
        }),
        description="Principal consultant specializing in organizational development and technology integration",
        notes="Comprehensive biography and professional background available",
        tags=json.dumps(["consultant", "principal", "organizational_development", "technology"]),
        metadata=json.dumps({
            "privileged_status": "primary_user",
            "primary_user": True,
            "consultation_rate": "executive"
        }),
        active=True
    )


def create_memory_from_interaction(user_input: str, response: str, entity_id: Optional[Union[int, str]] = None) -> Memory:
    """Create a memory from an interaction"""
    return Memory(
        entity_id=entity_id,
        memory_type=MemoryType.INTERACTION.value,
        title=f"Conversation: {user_input[:50]}...",
        content=f"User: {user_input}\n\nAssistant: {response}",
        context=json.dumps({
            "interaction_type": "conversation",
            "user_input_length": len(user_input),
            "response_length": len(response)
        }),
        importance=0.6,  # Default importance for interactions
        tags=json.dumps(["conversation", "interaction"]),
        active=True
    )


def parse_json_safely(json_string: Optional[str], default: Any = None) -> Any:
    """Safely parse JSON string with fallback"""
    if not json_string:
        return default
    try:
        return json.loads(json_string)
    except (json.JSONDecodeError, TypeError):
        return default


# Export all models and functions
__all__ = [
    'EntityType', 'PersonType', 'MemoryType',
    'Entity', 'Memory', 'Interaction', 'SearchRequest', 'SearchResult', 'MCPToolResult',
    'validate_entity_type', 'validate_person_type', 'validate_memory_type',
    'validate_importance', 'validate_sentiment',
    'create_privileged_entity', 'create_memory_from_interaction', 'parse_json_safely'
]
