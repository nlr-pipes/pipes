import secrets
import string

from datetime import datetime, timezone
from typing import Any

from dateutil import parser


class ENTITY_ABBR:
    # Source objects
    CONFIG_SOURCE     = "CS"   # Config source
    DIAGRAM_SOURCE    = "DS"   # Diagram source

    # Catalog objects
    CATALOG_PROJECT   = "CP"  # Catalog project
    CATALOG_MODEL     = "CM"  # Catalog model
    CATALOG_DATASET   = "CD"  # Catalog dataset

    # Project objects
    PROJECT           = "P"   # Project
    PHASE             = "p"   # Phase
    MODEL             = "M"   # Model
    MODEL_RUN         = "m"   # Model run
    COSIMULATION      = "C"   # Co-simulation
    COSIMULATION_RUN  = "c"   # Co-simulation run
    HANDOFF           = "H"   # Handoff
    DATASET           = "D"   # Dataset
    TEAM              = "T"   # Team
    TASK              = "t"   # Task
    USER              = "U"   # User

    # Access objects
    ACCESS_GROUP      = "AG"  # Access group
    ACCESS_ROLE       = "AR"  # Access role
    GROUP_BINDING     = "GB"  # Group binding
    GROUP_MEMBERSHIP  = "GM"  # Group membership11


def parse_datetime(value: Any) -> datetime:
    """Parse datetime from given value"""
    if isinstance(value, datetime):
        return value
    else:
        value = str(value)

    value = parser.parse(value)

    # remove tzinfo
    native_value = value.astimezone(timezone.utc).replace(tzinfo=None)

    return native_value
