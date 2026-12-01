"""Compatibility imports; pure Node JSON diagnostics live in core."""

from knowledge_hub.core.json_errors import (
    NonFiniteJSON as NonFiniteJSON,
)
from knowledge_hub.core.json_errors import (
    lexical_error as lexical_error,
)
from knowledge_hub.core.json_errors import (
    position_error as position_error,
)
from knowledge_hub.core.json_errors import (
    syntax_error as syntax_error,
)
from knowledge_hub.core.json_errors import (
    unexpected_token as unexpected_token,
)
from knowledge_hub.core.json_errors import (
    validate_json as validate_json,
)
