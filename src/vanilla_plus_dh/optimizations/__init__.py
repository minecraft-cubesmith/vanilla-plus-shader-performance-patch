"""Performance options, independent from DH compatibility."""

from dataclasses import dataclass


@dataclass(frozen=True, kw_only=True)
class Optimization:
    """An image-preserving optimization with its own in-game switch.

    Attributes:
        identifier: Name used on the command line.
        summary: One-line explanation for the user.
        option: GLSL option that switches it on.
    """

    identifier: str
    summary: str
    option: str
