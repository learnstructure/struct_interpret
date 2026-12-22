"""ASCE 7-22 §§12.8.6–7 and 12.9.1.2 (pp. 126–127), §12.12.1 and Table 12.12-1 (pp. 133–134)."""

import math
from typing import Any, Dict, List, Literal, Sequence, Tuple

from struct_core import (
    AnalysisResult, CodeCheckResult, DriftStabilityReport, ElementResult, FrameStory,
    RSA_DRIFT_CHECK_TEXT, StoryDriftStabilityRow, frame_stories, node_elevation,
)
from struct_load import (
    DRIFT_LIMIT_STRUCTURE_TYPES, allowable_story_drift, calculate_design_story_drift,
    criteria_system, max_stability_coefficient, seismic_design_category, stability_coefficient,
)
from struct_load.codes.asce7_seismic import MOMENT_FRAME_SYSTEMS


def column_ends(model: Any, eid: Any) -> Tuple[Any, Any]:
    """(bottom node id, top node id) of a column."""
    nodes = {n.id: n for n in model.nodes}
    el = next(e for e in model.elements if e.id == eid)
    zi = node_elevation(model, nodes[el.start_node])
    zj = node_elevation(model, nodes[el.end_node])
    return (el.start_node, el.end_node) if zi <= zj else (el.end_node, el.start_node)


def _displacement(res: AnalysisResult, nid: Any, direction: str) -> float:
    nr = res.node_results.get(nid)
    if nr is None:
        nr = res.node_results.get(str(nid))
    if nr is None or nr.displacement is None:
        raise ValueError(f"Node {nid!r} has no displacement in result {res.analysis_case_id!r}.")
    return float(getattr(nr.displacement, f"u{direction}"))


def story_drifts(model: Any, res: AnalysisResult, story: FrameStory, direction: str) -> List[float]:
    """Relative lateral displacement (top minus bottom) of every column line in a story."""
    drifts = []
    for eid in story.column_ids:
        bottom, top = column_ends(model, eid)
        drifts.append(_displacement(res, top, direction) - _displacement(res, bottom, direction))
    return drifts


def story_shear(model: Any, load_pattern: Any, story: FrameStory, direction: str) -> float:
    """
    Lateral shear in a story from the loads of ``load_pattern`` applied above the story mid-height.

    Point loads at or above mid-height count fully; global distributed loads count by the part
    of the member length above mid-height. Local-axis distributed loads are not supported.
    """
    nodes = {n.id: n for n in model.nodes}
    elements = {e.id: e for e in model.elements}
    cut = 0.5 * (story.bottom + story.top)
    total = 0.0
    for pl in load_pattern.point_loads:
        if node_elevation(model, nodes[pl.node_id]) >= cut - 1e-9:
            total += getattr(pl, f"f{direction}")
    for dl in load_pattern.element_loads:
        w_start = getattr(dl, f"w{direction}")
        w_end = getattr(dl, f"w{direction}_end")
        if w_start == 0.0 and w_end == 0.0:
            continue
        if dl.is_local:
            raise ValueError(
                f"Story shear of case {load_pattern.id!r} needs global lateral loads; element "
                f"{dl.element_id!r} carries a local-axis distributed load."
            )
        el = elements[dl.element_id]
        n_i, n_j = nodes[el.start_node], nodes[el.end_node]
        z_i, z_j = node_elevation(model, n_i), node_elevation(model, n_j)
        length = math.dist(
            (n_i.x, n_i.y, n_i.z), (n_j.x, n_j.y, n_j.z)
        )
        xi1 = dl.start
        xi2 = dl.end
        z1 = z_i + xi1 * (z_j - z_i)
        z2 = z_i + xi2 * (z_j - z_i)
        z_lo, z_hi = min(z1, z2), max(z1, z2)
        load_len = length * (xi2 - xi1)
        if z_hi - z_lo <= 1e-12:
            fraction = 1.0 if z_lo >= cut - 1e-9 else 0.0
            avg_w = 0.5 * (w_start + w_end)
            total += avg_w * load_len * fraction
        else:
            z_a = max(cut, z_lo)
            if z_a < z_hi:
                t_a = (z_a - z_lo) / (z_hi - z_lo)
                w_lo = w_start if z1 <= z2 else w_end
                w_hi = w_end if z1 <= z2 else w_start
                w_cut = w_lo + t_a * (w_hi - w_lo)
                w_trap = 0.5 * (w_cut + w_hi)
                total += w_trap * load_len * (1.0 - t_a)

    for epl in load_pattern.element_point_loads:
        f = getattr(epl, f"f{direction}")
        if f == 0.0:
            continue
        if epl.is_local:
            raise ValueError(
                f"Story shear of case {load_pattern.id!r} needs global lateral loads; element point load on "
                f"{epl.element_id!r} is local-axis."
            )
        el = elements[epl.element_id]
        n_i, n_j = nodes[el.start_node], nodes[el.end_node]
        z_i, z_j = node_elevation(model, n_i), node_elevation(model, n_j)
        xi = epl.position
        z_pl = z_i + xi * (z_j - z_i)
        if z_pl >= cut - 1e-9:
            total += f
    return abs(total)


def midheight_axial(er: ElementResult) -> float:
    return min(er.forces, key=lambda s: abs(s.station - 0.5)).P


def story_axial_load(
    stories_cols: Sequence[Any], case_results: Dict[str, AnalysisResult], factors: Dict[str, float]
) -> float:
    """Total factored compression sum(Pu) carried by the columns (mid-height axial force)."""
    total = 0.0
    for eid in stories_cols:
        p = 0.0
        for cid, fac in factors.items():
            res = case_results.get(cid)
            if res is None or eid not in res.element_results:
                continue
            p += fac * midheight_axial(res.element_results[eid])
        total += -p  # solver axial force is tension positive
    return total


def gravity_story_load(
    project: Any, case_results: Dict[str, AnalysisResult], dead_ids: Sequence[str], live_ids: Sequence[str]
) -> Dict[int, float]:
    """
    Px per story: column compression under 1.0D + 0.4L. ASCE 7-22 §12.8.6.1 expected gravity is at
    least 1.0D + 0.5L with L = 0.4 L0 (0.8 L0 above 100 psf); 0.5 x 0.8 = 0.4 covers both.
    """
    missing = [cid for cid in (*dead_ids, *live_ids) if cid not in case_results]
    if missing:
        raise ValueError(
            "ASCE 7-22 §12.8.7 stability check (Px) requires solved static results for all dead and live "
            f"load patterns; missing: {missing}."
        )
    factors = {cid: 1.0 for cid in dead_ids}
    factors.update({cid: 0.4 for cid in live_ids})
    return {
        s.index: story_axial_load(s.column_ids, case_results, factors) for s in frame_stories(project.model)
    }



def unchecked_report(procedure: Literal["elf", "rsa"], reason: str) -> DriftStabilityReport:
    """Use the same explanation as the RSA summary for shared prerequisites."""
    reasons = {
        **RSA_DRIFT_CHECK_TEXT,
        "no_criteria": "ASCE 7-22 §12.8.6 requires seismic criteria for design drift.",
        "no_elf_basis": "No ELF lateral cases are recorded for ASCE 7-22 §12.8.6.",
        "no_case_parameters": "Story drifts were not checked: the ELF pattern was imported from SAP2000 or ETABS, "
                              "and the program states no C_d and I_e for it (ASCE 7-22 §12.8.6, §12.8.7).",
    }
    return DriftStabilityReport(code="ASCE 7-22", procedure=procedure, status="not_checked",
                                unchecked_code=reason, unchecked_reason=reasons[reason], rows=[])


def evaluate_drift_stability(
    project: Any,
    drifts: Dict[Tuple[int, str], Tuple[float, float]],
    shears: Dict[Tuple[int, str], float],
    px: Dict[int, float],
    *,
    procedure: Literal["elf", "rsa"],
    structure_type: str,
    case_parameters: Dict[str, Any],
) -> Tuple[DriftStabilityReport, List[CodeCheckResult]]:
    """Evaluate zero-based story inputs (maximum and mean elastic drift, Vx, Px) in model units.

    ``case_parameters`` maps each direction to the ``SeismicDesignParameters`` of the case that produced its
    displacements (an ELF pattern's ``ElfInputs.parameters``, an imported ELF pattern's ``ElfRecord.program_values``,
    a response spectrum case's ``design`` block; each has ``cd`` and ``importance_factor``): the
    design drift C_d δ/I_e (§12.8.6) and θ_max = 0.5/(β C_d) (§12.8.7) use its C_d and I_e (D27 decision 2). The
    allowable drift (Table 12.12-1, §12.12.1.1) uses the Risk Category, the system, ρ, and the SDC of
    ``Project.seismic_criteria``, which govern the design."""
    if structure_type not in DRIFT_LIMIT_STRUCTURE_TYPES:
        raise ValueError(f"Unknown ASCE 7-22 Table 12.12-1 structure_type {structure_type!r}.")
    criteria = project.seismic_criteria
    if criteria is None:
        return unchecked_report(procedure, "no_criteria"), []
    stories = {s.index: s for s in frame_stories(project.model)}
    if not stories or not drifts:
        return unchecked_report(procedure, "no_frame_stories"), []
    if any(d not in criteria.systems or not criteria.systems[d].has_system for _, d in drifts):
        return unchecked_report(procedure, "no_system"), []
    if criteria.risk_category is not None:
        risk_category = criteria.risk_category
    else:
        ie_to_rc = [(1.0, "II"), (1.25, "III"), (1.5, "IV")]
        risk_category = next(rc for val, rc in ie_to_rc if math.isclose(criteria.importance_factor, val, rel_tol=1e-9))

    sdc = (
        seismic_design_category(criteria)
        if criteria.site is not None and criteria.site.s1 is not None
        else None
    )
    rows = []
    checks = []
    names = {level.elevation: level.name for level in project.model.stories}
    missing = sorted({d for _, d in drifts} - set(case_parameters))
    if missing:
        raise ValueError(f"The drift check needs the C_d and I_e of the case of direction(s) {missing}.")
    for (s_idx, direction), (delta_max, delta_mean) in sorted(drifts.items()):
        story = stories[s_idx]
        sys_d = criteria_system(criteria, direction)
        case_d = case_parameters[direction]
        if (
            sdc is None
            and sys_d.system_type is not None
            and sys_d.system_type in MOMENT_FRAME_SYSTEMS
            and sys_d.redundancy_factor > 1.0
        ):
            raise ValueError(
                f"Direction '{direction}' is a moment frame with rho = {sys_d.redundancy_factor:g}, but the "
                "Seismic Design Category is unknown (site.s1 is unset); ASCE 7-22 §12.12.1.1 (Delta_a / rho in "
                "SDC D-F) cannot be evaluated without S_1."
            )
        theta_max = max_stability_coefficient(case_d.cd)
        vx = shears[(s_idx, direction)]
        theta = stability_coefficient(px[s_idx], delta_mean, vx, story.height)
        # Preserve the original demand for failed stories. Above theta_max, §12.8.7 requires redesign.
        amplification = 1.0 / (1.0 - theta) if 0.10 < theta < 1.0 else 1.0
        design_drift = calculate_design_story_drift(delta_max, 0.0, case_d.cd, case_d.importance_factor) * amplification
        allowable = allowable_story_drift(
            story.height,
            risk_category=risk_category,
            structure_type=structure_type,
            system_type=sys_d.system_type,
            seismic_design_category=sdc,
            redundancy_factor=sys_d.redundancy_factor,
        )
        rho_applied = sys_d.system_type in MOMENT_FRAME_SYSTEMS and sdc in ("D", "E", "F")
        row = StoryDriftStabilityRow(
            story=s_idx + 1, direction=direction, story_name=names.get(story.top),
            bottom_elevation=story.bottom, elevation=story.top, height=story.height,
            elastic_drift_max=delta_max, elastic_drift_mean=delta_mean, story_shear=vx,
            gravity_load_px=px[s_idx], design_drift=design_drift, drift_ratio=design_drift / story.height,
            allowable_drift=allowable, allowable_drift_ratio=allowable / story.height,
            drift_passed=design_drift <= allowable, stability_coefficient=theta,
            stability_coefficient_max=theta_max, stability_passed=theta <= theta_max,
            p_delta_amplification=amplification, rho_applied=rho_applied,
        )
        rows.append(row)
        checks.extend(_checks(row, sys_d, case_d))
    return DriftStabilityReport(code="ASCE 7-22", procedure=procedure, status="checked",
                                structure_type=structure_type, risk_category=risk_category, rows=rows), checks


def checks_from_drift_report(
    project: Any, report: DriftStabilityReport, case_parameters: Dict[str, Any]
) -> List[CodeCheckResult]:
    """Build ASCE 7-22 §§12.12.1 and 12.8.7 CodeCheckResult items directly from a checked DriftStabilityReport;
    ``case_parameters`` as in :func:`evaluate_drift_stability`."""
    if report.status != "checked" or not report.rows:
        return []
    criteria = project.seismic_criteria
    if criteria is None:
        return []
    checks: List[CodeCheckResult] = []
    for row in report.rows:
        sys_d = criteria_system(criteria, row.direction)
        checks.extend(_checks(row, sys_d, case_parameters[row.direction]))
    return checks


def _checks(row: StoryDriftStabilityRow, sys_d: Any, case_d: Any) -> List[CodeCheckResult]:
    checks = []
    design_drift, allowable = row.design_drift, row.allowable_drift
    theta, theta_max = row.stability_coefficient, row.stability_coefficient_max
    amplification = row.p_delta_amplification
    reduced_note = (
        f", §12.12.1.1 Delta_a/rho applied (rho={sys_d.redundancy_factor:g})"
        if row.rho_applied
        else ""
    )
    checks.append(
        CodeCheckResult(
            clause="ASCE 7-22 §12.12.1",
            limit_state="story_drift",
            description=f"Story {row.story} ({row.direction}): design story drift Cd*delta_xe/Ie <= Delta_a",
            demand=design_drift, capacity=allowable, dcr=design_drift / allowable,
            passed=bool(design_drift <= allowable),
            messages=[
                f"drift ratio {row.drift_ratio:.4f} (Cd={case_d.cd:g}, "
                f"Ie={case_d.importance_factor:g}, rho={sys_d.redundancy_factor:g}{reduced_note})"
                + (f", P-delta amplification 1/(1-theta) = {amplification:.3f}" if amplification > 1.0 else "")
            ],
        )
    )
    checks.append(
        CodeCheckResult(
            clause="ASCE 7-22 §12.8.7",
            limit_state="stability",
            description=f"Story {row.story} ({row.direction}): stability coefficient theta <= theta_max",
            demand=theta, capacity=theta_max, dcr=theta / theta_max, passed=bool(theta <= theta_max),
        )
    )
    return checks
