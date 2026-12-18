"""Launch a separate local selection experiment, leaving the Phase B demo alone."""
from review_phase_b import start

if __name__ == "__main__":
    start(selection=True)
