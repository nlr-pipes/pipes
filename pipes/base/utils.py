import random
import string

from datetime import datetime, timezone
from typing import Any

from dateutil import parser


class BUILT_IN_PREFIX:
    # Source objects
    CONFIG_SOURCE     = "CS"   # Config source
    DIAGRAM_SOURCE    = "DS"   # Diagram source
    SOURCE_BINDING    = "SB"   # Source binding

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
    GROUP_MEMBERSHIP  = "GM"  # Group membership

    # Other objects
    ACCOUNT           = "A"   # Account
    ORGANIZATION      = "O"   # Organization



def generate_object_public_id(prefix):
    """Generates a unique object ID with the given prefix."""
    length = 6

    # Generate 6 random characters from a-zA-Z0-9
    chars = ''.join(random.choices(string.ascii_letters + string.digits, k=length))

    return f"{prefix}-{chars}"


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
