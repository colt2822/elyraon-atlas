"""Scientific verdicts on three separate axes. No axis is ever derived from another."""
from enum import Enum


class Verdict(str, Enum):
    UNTESTED = "UNTESTED"
    NUMERICALLY_CONSISTENT = "NUMERICALLY_CONSISTENT"
    INDEPENDENTLY_REPRODUCED = "INDEPENDENTLY_REPRODUCED"
    SENSITIVE_TO_ASSUMPTIONS = "SENSITIVE_TO_ASSUMPTIONS"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    PHYSICALLY_INCONSISTENT = "PHYSICALLY_INCONSISTENT"
    NUMERICAL_ARTIFACT = "NUMERICAL_ARTIFACT"
    REJECTED = "REJECTED"


def numerical(*, ran=False, converged=False, outcome_flips=False, independent_match=False,
              preregistered_at=None, compared_at=None):
    """Arithmetic only: says nothing about whether the model is right."""
    if not ran:
        return Verdict.UNTESTED
    if outcome_flips:
        return Verdict.NUMERICAL_ARTIFACT
    if not converged:
        return Verdict.INSUFFICIENT_EVIDENCE
    if independent_match and preregistered_at and compared_at and preregistered_at < compared_at:
        return Verdict.INDEPENDENTLY_REPRODUCED
    return Verdict.NUMERICALLY_CONSISTENT


def model_validity(*, tested=False, violations=(), flips_within_uncertainty=False):
    """No positive verdict exists here: nothing has been compared with an experiment."""
    if not tested:
        return Verdict.UNTESTED
    if violations:
        return Verdict.PHYSICALLY_INCONSISTENT
    if flips_within_uncertainty:
        return Verdict.SENSITIVE_TO_ASSUMPTIONS
    return Verdict.INSUFFICIENT_EVIDENCE


def claim(*, tested=False, fails_at_measured_inputs=False):
    """A published launch state, not the physics model. REJECTED does not rule out a retuned state."""
    if not tested:
        return Verdict.UNTESTED
    return Verdict.REJECTED if fails_at_measured_inputs else Verdict.INSUFFICIENT_EVIDENCE


def engineering(*, tested=False, contradicts_measured_material=False):
    if not tested:
        return Verdict.UNTESTED
    return Verdict.REJECTED if contradicts_measured_material else Verdict.INSUFFICIENT_EVIDENCE
