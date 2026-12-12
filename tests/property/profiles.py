"""Hypothesis settings selected for generated-input checks only."""

from hypothesis import settings

_DEFAULT = settings.get_profile("default")
# Do not overwrite Hypothesis's built-in "ci" profile: it may already be active.
_CI = settings(parent=_DEFAULT, derandomize=True, deadline=None, database=None, max_examples=100)
_property_profile = _CI

settings.register_profile(
    "explore", parent=_DEFAULT, deadline=None, max_examples=10 * _CI.max_examples
)


def configure_property_settings(*, explicit_profile: bool) -> None:
    global _property_profile
    active = settings.get_profile(settings.get_current_profile_name())
    if explicit_profile:
        _property_profile = active
    elif active.verbosity != _CI.verbosity or active.phases != _CI.phases:
        # Preserve --hypothesis-verbosity and --hypothesis-explain without an
        # explicit profile, while applying the property tests' CI defaults.
        _property_profile = settings(parent=_CI, verbosity=active.verbosity, phases=active.phases)
    else:
        _property_profile = _CI


def property_settings(*, max_examples_percent: int = 100) -> settings:
    if max_examples_percent == 100:
        return _property_profile
    return settings(
        parent=_property_profile,
        max_examples=_property_profile.max_examples * max_examples_percent // 100,
    )
