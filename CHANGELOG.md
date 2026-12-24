# Changelog

## [Unreleased]

### Changed — C40b Part 0 (D26), 23 December 2026 (S_1 required)

- The drift check takes the Seismic Design Category wherever the criteria have site values. The message about a moment frame with
  rho > 1.0 names the missing site values instead of S_1.

### Changed — D27 S3b, 22 December 2026 (generator outputs, design preferences, axis casing; schema stays 3.0.0)

- The `no_case_parameters` text says that the program states no C_d and I_e for the imported ELF pattern;
  `evaluate_drift_stability` documents the program values of an imported pattern as case parameters (any object with
  `cd` and `importance_factor`).

### Changed — D27 S3a, 21 December 2026 (seismic parameters and spectrum functions; schema stays 3.0.0)

- `evaluate_drift_stability(..., case_parameters)` and `checks_from_drift_report(project, report,
  case_parameters)` take the `SeismicDesignParameters` of the case of each direction: the design drift C_d δ/I_e
  (ASCE 7-22 §12.8.6) and θ_max = 0.5/(β C_d) (§12.8.7) use its C_d and I_e. The allowable drift (Table 12.12-1,
  §12.12.1.1) keeps the Risk Category, system, ρ, and SDC of `Project.seismic_criteria`.
- Test: `test_drift_uses_the_c_d_and_i_e_of_the_case_not_the_criteria`; README example updated.

### Changed — D27 S2, 21 December 2026 (names and closed sets; schema stays 3.0.0)

- `story_shear` takes `load_pattern` (a `LoadPattern`).

### Changed — D27 S1, 21 December 2026 (schema 3.0.0)

- No code change. The README reads analysis results from `project.analysis_results[case_id]` and model data from
  `project.model`.

### Added — C35, 21 December 2026 (D26 stage 1)

- Tagged `CodeCheckResult.limit_state` in `asce7_22/drift_stability.py` (`"story_drift"` for ASCE 7-22 §12.12.1,
  `"stability"` for ASCE 7-22 §12.8.7). No numerical changes.

### C33, 21 December 2026

- Covered missing dead and missing live results in `gravity_story_load`.

### Changed
- **C32 correction (B1b), 20 December 2026.** `gravity_story_load` now raises `ValueError` when any dead or live
  load case result required for ASCE 7-22 §12.8.7 `Px` is missing from `case_results`, rather than dropping it.

### Added
- **C29 (B8), 20 December 2026.** Added `checks_from_drift_report(project, report)` in
  `struct_interpret.asce7_22.drift_stability` to rebuild ASCE 7-22 §§12.12.1 and 12.8.7 `CodeCheckResult`
  items directly from a checked `DriftStabilityReport` without parsing messages.
  Test: `tests/test_asce7_22_drift_stability.py`.
- **C19, 18 December 2026.** Added the shared story extraction functions and ASCE 7-22 ELF and RSA
  drift and P-delta evaluation. The caller supplies the Table 12.12-1 row. Hand calculations cover
  drift, stability, amplification and allowable limits.
