"""Registry of version-specific patches.

To support another release, add a module like ``v3_3`` and list it here.
"""

from dataclasses import dataclass
from typing import Protocol

from vanilla_plus_dh.edits import Edit
from vanilla_plus_dh.optimizations import Optimization
from vanilla_plus_dh.optimizations import v3_3 as optimizations_v3_3
from vanilla_plus_dh.patches import v3_3
from vanilla_plus_dh.recommended import V3_3, RecommendedSettings
from vanilla_plus_dh.validation import SupportedVersion


class EditBuilder(Protocol):
    """Function that builds the DH compatibility edits of a release."""

    def __call__(self, *, properties: str) -> tuple[Edit, ...]:
        """Build the edits.

        Args:
            properties: Original content of ``shaders.properties``, because one edit
                extends a line of it.

        Returns:
            Edits in the order in which they are applied.
        """


class PerformanceEditBuilder(Protocol):
    """Function that builds the edits for the performance options of a release."""

    def __call__(self, *, enabled: frozenset[str]) -> tuple[Edit, ...]:
        """Build the edits.

        Args:
            enabled: Identifiers of the optimizations that start switched on.

        Returns:
            Edits in the order in which they are applied.
        """


@dataclass(frozen=True, kw_only=True)
class VersionPatch:
    """Everything needed to patch one shader release.

    Attributes:
        version: Identity of the release.
        build_edits: Builds the DH compatibility edits.
        optimizations: Optimizations that ``--optimize`` can switch on.
        build_performance_edits: Builds the edits that add the performance options.
        recommended: Settings that a normal run starts with.
    """

    version: SupportedVersion
    build_edits: EditBuilder
    optimizations: tuple[Optimization, ...]
    build_performance_edits: PerformanceEditBuilder
    recommended: RecommendedSettings


VERSION_PATCHES: tuple[VersionPatch, ...] = (
    VersionPatch(
        version=v3_3.VERSION,
        build_edits=v3_3.build_edits,
        optimizations=optimizations_v3_3.OPTIMIZATIONS,
        build_performance_edits=optimizations_v3_3.build_edits,
        recommended=V3_3,
    ),
)
