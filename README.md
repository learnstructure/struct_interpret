# struct_interpret

**Project schema 3.0.0**

Read analysis results from `project.analysis_results[case_id]` and model data from `project.model`. Earlier project files are refused without conversion.

This package evaluates structural analysis results. It depends on `struct_core` and `struct_load`.
From the ecosystem root, run `python -m pip install --no-deps --no-build-isolation -e struct_interpret/`.
Run `python -m pytest -q` inside this folder.

## ASCE 7-22 story drift and stability

For a cracked frame with seismic criteria and design-level response, pass model-unit values to
`struct_interpret.asce7_22.drift_stability`. For example, for the first story of a project with an X system,

```python
from struct_interpret.asce7_22.drift_stability import evaluate_drift_stability

eq_x = next(lp for lp in project.model.load_patterns if lp.id == "EQ_X")
elf_x = eq_x.elf_record.inputs.parameters  # the seismic parameters of the ELF pattern
report, checks = evaluate_drift_stability(
    project, drifts={(0, "x"): (0.012, 0.010)}, shears={(0, "x"): 100}, px={0: 4000},
    procedure="elf", structure_type="all_other", case_parameters={"x": elf_x},
)
```

`case_parameters` maps each direction to the `SeismicDesignParameters` of the case that produced its
displacements: an ELF pattern's `ElfInputs.parameters` or a response spectrum case's `design` block. The design
drift $C_d \delta / I_e$ (§12.8.6) and $\theta_{max} = 0.5/(\beta C_d)$ (§12.8.7) use the $C_d$ and $I_e$ of that
case. The allowable drift (Table 12.12-1, §12.12.1.1) uses the Risk Category, the system, $\rho$, and the SDC of
`Project.seismic_criteria`, which govern the design.

Inputs use zero-based frame indices. Each pair contains the governing column-line drift and the mean elastic
drift. `story_drifts`, `story_shear`, `story_axial_load` and `gravity_story_load` extract the static inputs. Missing dead or live case results raise `ValueError` in `gravity_story_load`.
RSA supplies modal combinations at design level (§12.9.1.2). Use the same displacement scaling for the
mean drift and shear in Eq. 12.8-18. The RSA force summary can have a different scale.

The required `structure_type` selects one of `struct_load.DRIFT_LIMIT_STRUCTURE_TYPES` in Table 12.12-1.
The caller establishes row eligibility. The single-story exemption is outside this check. The evaluator
uses the frame displacement difference under §§12.8.6.3–5 and excludes diaphragm deformation.
It checks the moment-frame limit in §12.12.1.1 and uses the existing β = 1 convention in Eq. 12.8-19.
Above θ_max the stability check fails and §12.8.7 requires redesign. A reported amplified drift cannot
establish stability.

Rows use one-based story numbers and lowercase directions. The corresponding checks are ordered by row,
drift first and stability second, carrying stable `limit_state` values `"story_drift"` and `"stability"`. `checks_from_drift_report(project, report, case_parameters)` rebuilds those structured
checks from a checked `DriftStabilityReport` (returning `[]` when unchecked or missing criteria). Use
`unchecked_report` for an ineligible analysis such as gross stiffness (§12.7.3 item 1) or an elastic
spectrum. An unchecked report contains a reason and no rows.
