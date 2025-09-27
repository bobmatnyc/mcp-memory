"""
Data models module

Provides dataclasses and enums for entities, memories, and interactions.
"""

from .models import (
    Entity,
    Memory,
    Interaction,
    EntityType,
    PersonType,
    MemoryType,
    validate_entity_type,
    validate_person_type,
    validate_memory_type,
    validate_importance,
    validate_sentiment,
    create_memory_from_interaction,
    parse_json_safely
)

__all__ = [
    'Entity',
    'Memory',
    'Interaction',
    'EntityType',
    'PersonType',
    'MemoryType',
    'validate_entity_type',
    'validate_person_type',
    'validate_memory_type',
    'validate_importance',
    'validate_sentiment',
    'create_memory_from_interaction',
    'parse_json_safely',
]