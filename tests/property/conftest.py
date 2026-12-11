"""Hypothesis profiles for generated-input checks."""

from hypothesis import settings

settings.register_profile(
    "ci",
    parent=settings.get_profile("default"),
    derandomize=True,
    deadline=None,
    database=None,
    max_examples=100,
)
settings.register_profile(
    "explore",
    parent=settings.get_profile("default"),
    derandomize=False,
    deadline=None,
    max_examples=10 * settings.get_profile("ci").max_examples,
)
# The Hypothesis pytest plugin applies an explicit --hypothesis-profile after
# initial conftests are imported (including in xdist workers).
settings.load_profile("ci")
