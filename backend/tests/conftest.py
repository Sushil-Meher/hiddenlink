"""Property tests check correctness, not speed. Without this, a busy machine (for example while the local model is running)
makes them fail on Hypothesis's default 200 ms time limit per example."""
from hypothesis import settings

settings.register_profile("hiddenlink", deadline=None)
settings.load_profile("hiddenlink")
