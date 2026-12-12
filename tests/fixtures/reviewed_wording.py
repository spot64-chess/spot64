"""Project a detector result to the wording stored in the original recordings."""

from spot64.explanations.reviewed_proof import IdeaMatch


def recorded_wording(match: IdeaMatch | None) -> tuple[int, str, str] | None:
    if match is None:
        return None
    observation = match.observation
    if isinstance(observation, tuple):
        observation = " ".join(observation)
    consequence = match.consequence
    if match.recapture is not None:
        consequence = f"{consequence} {match.recapture}"
    return match.ply, observation, consequence
