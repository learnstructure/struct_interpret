"""Independent one-column checks in kN and m. ASCE 7-22 pp. 126–127 and 133–134."""
from types import SimpleNamespace as NS

import pytest


def _project(cd, s1, risk, ie):
    model = NS(dimension="2D", nodes=[NS(id=1, x=0, y=0), NS(id=2, x=0, y=4)],
               elements=[NS(id=1, start_node=1, end_node=2)], stories=[NS(name="Roof", elevation=4)])
    system = NS(has_system=True, system_type="rc_omf", cd=cd, redundancy_factor=1.3)
    criteria = NS(site=NS(sds=.8, sd1=.4, s1=s1), importance_factor=ie, risk_category=risk, systems={"x": system})
    return NS(model=model, seismic_criteria=criteria)


@pytest.mark.parametrize("cd,px,limit,amp", [
    (2.5, 4000, .20, 1.), (2.5, 6000, .20, 1/.85), (2.5, 8000, .20, 1/.8),
    (5.5, 2000, .10, 1.), (1.5, 2000, .25, 1.),
])
def test_c19_equations(cd, px, limit, amp):
    from struct_interpret.asce7_22.drift_stability import evaluate_drift_stability

    report, checks = evaluate_drift_stability(
        _project(cd, .4, "III", 1.25), {(0, "x"): (.012, .01)}, {(0, "x"): 100.}, {0: px},
        procedure="elf", structure_type="all_other")
    row, = report.rows
    assert row.story_name == "Roof" and row.story == 1
    assert row.stability_coefficient == pytest.approx((px / 4) / (100 / .01))
    assert row.stability_coefficient_max == limit and row.stability_passed
    assert row.p_delta_amplification == pytest.approx(amp)
    assert row.design_drift == pytest.approx(cd * .012 / 1.25 * amp)
    assert checks[0].demand == row.design_drift and checks[1].capacity == limit


@pytest.mark.parametrize("kind,ratio", [
    ("four_stories_or_less", .025), ("masonry_cantilever_shear_wall", .01),
    ("other_masonry_shear_wall", .007), ("all_other", .020),
])
def test_c19_table(kind, ratio):
    from struct_interpret.asce7_22.drift_stability import evaluate_drift_stability

    project = _project(2.5, .3, "II", 1.)
    project.seismic_criteria.systems["x"].system_type = "steel_ebf"
    report, _ = evaluate_drift_stability(project, {(0, "x"): (.01, .01)}, {(0, "x"): 100}, {0: 1000},
                                         procedure="elf", structure_type=kind)
    assert report.rows[0].allowable_drift == pytest.approx(4 * ratio)
    assert not report.rows[0].rho_applied


@pytest.mark.parametrize("s1,risk,ie,ratio", [(.4, "II", 1., .02), (.8, "III", 1.25, .015), (.8, "IV", 1.5, .01)])
def test_c19_moment_frame_d_e_f(s1, risk, ie, ratio):
    from struct_interpret.asce7_22.drift_stability import evaluate_drift_stability

    report, _ = evaluate_drift_stability(_project(2.5, s1, risk, ie), {(0, "x"): (.01, .01)},
                                         {(0, "x"): 100}, {0: 1000}, procedure="rsa", structure_type="all_other")
    assert report.rows[0].rho_applied
    assert report.rows[0].allowable_drift == pytest.approx(4 * ratio / 1.3)


def test_c19_required_row_and_skips():
    from struct_interpret.asce7_22.drift_stability import evaluate_drift_stability, unchecked_report

    project = _project(2.5, .4, "II", 1.)
    with pytest.raises(TypeError, match="structure_type"):
        evaluate_drift_stability(project, {}, {}, {}, procedure="elf")
    with pytest.raises(ValueError, match="12.12-1"):
        evaluate_drift_stability(project, {}, {}, {}, procedure="elf", structure_type="other")
    for reason in ("no_frame_stories", "no_system", "no_criteria"):
        drifts = {} if reason == "no_frame_stories" else {(0, "y"): (.01, .01)}
        if reason == "no_criteria":
            project.seismic_criteria = None
        report, checks = evaluate_drift_stability(project, drifts, {}, {}, procedure="elf", structure_type="all_other")
        assert report.unchecked_code == reason and report.unchecked_reason and not report.rows and not checks
    for reason in ("gross_sections", "elastic_spectrum", "no_elf_basis"):
        report = unchecked_report("elf" if reason == "no_elf_basis" else "rsa", reason)
        assert report.status == "not_checked" and report.unchecked_reason and report.unchecked_code == reason


def test_checks_from_drift_report_matches_evaluate_and_skips_unchecked():
    from struct_interpret.asce7_22.drift_stability import (
        checks_from_drift_report,
        evaluate_drift_stability,
        unchecked_report,
    )

    project = _project(5.5, 0.4, "II", 1.0)
    report, expected = evaluate_drift_stability(
        project, {(0, "x"): (0.012, 0.01)}, {(0, "x"): 100.0}, {0: 2000.0},
        procedure="rsa", structure_type="all_other",
    )
    rebuilt = checks_from_drift_report(project, report)
    assert rebuilt == expected
    assert checks_from_drift_report(project, unchecked_report("rsa", "elastic_spectrum")) == []
    project.seismic_criteria = None
    assert checks_from_drift_report(project, report) == []
