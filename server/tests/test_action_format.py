from pathlib import Path

from bench.action_format import cases, diagnose


def test_diagnostics_never_admit_malformed_actions():
    for answer, shape in (
        ("click:(320,368)", ":(N,N)"),
        ("click:320, 368", ":N,_N"),
        ("click：320，368", "：N，N"),
    ):
        assert diagnose(answer, "stop", False) == ("invalid", shape, "correct")
    assert diagnose("click:320,368", "length", False)[0] == "invalid"
    assert diagnose("click:960,368", "stop", False)[0] == "wrong"
    assert diagnose("click:320,368\nclick:960,368", "stop", False)[2] == "unknown"


def test_replay_balances_fresh_targets_and_prompt_variants():
    root = Path(__file__).resolve().parents[1] / "docs"
    inputs = [root / f"h20-overlap-{name}.csv" for name in ("matrix", "interrupt")]
    plans = list(cases(inputs))
    assert len(plans) == 480
    for first, second in zip(plans[::2], plans[1::2], strict=True):
        assert first[:4] == second[:4]
        assert {first[-1], second[-1]} == {"original", "strict"}
    for size, count in (("short", 20), ("cross", 40)):
        for target in (0, 1):
            assert (
                sum(
                    1
                    for p in plans
                    if p[0] == "fresh" and p[2] == size and p[3] == target and p[4] == 0
                )
                == count
            )
