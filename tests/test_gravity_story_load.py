import pytest

from struct_interpret.asce7_22.drift_stability import gravity_story_load


@pytest.mark.parametrize("missing", ["Dead", "Live"])
def test_gravity_story_load_requires_each_result(missing):
    results = {key: object() for key in ("Dead", "Live") if key != missing}
    with pytest.raises(ValueError, match=f"missing: .*{missing}"):
        gravity_story_load(None, results, ["Dead"], ["Live"])
