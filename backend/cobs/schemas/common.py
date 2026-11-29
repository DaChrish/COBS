from typing import Annotated

from pydantic import StringConstraints

# Usernames are trimmed before validation, so "  Max " is stored as "Max".
Username = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]

# Applies only to newly chosen passwords; existing accounts may have shorter ones.
NewPassword = Annotated[str, StringConstraints(min_length=8, max_length=200)]

# Display names are trimmed before validation, like usernames.
TournamentName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
CubeName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
AreaName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]

# First and last name of an account, trimmed like usernames.
PersonName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


def blank_to_none(value):
    """Empty or whitespace-only text counts as not sent (for optional names)."""
    if isinstance(value, str) and not value.strip():
        return None
    return value
