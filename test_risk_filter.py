"""Unit tests for _apply_risk_filter in pipeline_runner."""

from pipeline_runner import _apply_risk_filter


def _make_classify(code, reasoning="", confidence="high"):
    return {"code": code, "reasoning": reasoning, "confidence": confidence}


def _make_verify(status="VERIFIED", reasoning="", comment="Match: Classifier + Verifier: 6204699000"):
    return {"status": status, "reasoning": reasoning, "comment": comment}


def _run_test(name, classify, verify, expected_status, expected_return):
    all_classify = [classify]
    all_verify = [verify]
    result = _apply_risk_filter(0, all_classify, all_verify)
    actual_status = all_verify[0]["status"]
    ok = result == expected_return and actual_status == expected_status
    mark = "PASS" if ok else "FAIL"
    print(f"  [{mark}] {name}")
    if not ok:
        print(f"         expected return={expected_return}, status={expected_status}")
        print(f"         got     return={result}, status={actual_status}")
    return ok


def main():
    print("Running risk filter unit tests...\n")
    results = []

    # 1. VERIFIED + catch-all code + reasoning marker → CONFLICT
    results.append(_run_test(
        "VERIFIED + code 6204699000 + 'по умолчанию' → CONFLICT",
        _make_classify("6204699000", reasoning="Классифицирован по умолчанию, сайт недоступен"),
        _make_verify("VERIFIED", comment="Match: Classifier + Verifier: 6204699000"),
        expected_status="CONFLICT",
        expected_return=True,
    ))

    # 2. VERIFIED + white-list code 7117900000 + marker → stays VERIFIED
    results.append(_run_test(
        "VERIFIED + code 7117900000 (whitelist) + marker → VERIFIED",
        _make_classify("7117900000", reasoning="по умолчанию — бижутерия прочая"),
        _make_verify("VERIFIED", comment="Match: Classifier + Verifier: 7117900000"),
        expected_status="VERIFIED",
        expected_return=False,
    ))

    # 3. VERIFIED + white-list code 6109100000 + 'default' → stays VERIFIED
    results.append(_run_test(
        "VERIFIED + code 6109100000 (whitelist) + 'default' → VERIFIED",
        _make_classify("6109100000", reasoning="default to cotton t-shirt subheading"),
        _make_verify("VERIFIED", comment="Match: Classifier + Verifier: 6109100000"),
        expected_status="VERIFIED",
        expected_return=False,
    ))

    # 4. CONFLICT + markers → stays CONFLICT (not re-processed)
    results.append(_run_test(
        "CONFLICT + markers → stays CONFLICT (filter skips)",
        _make_classify("6204699000", reasoning="по умолчанию"),
        _make_verify("CONFLICT", comment="No match. Classifier: 6204699000, Verifier: 6204620000"),
        expected_status="CONFLICT",
        expected_return=False,
    ))

    # 5. VERIFIED + clean code 6204420000, no markers → stays VERIFIED
    results.append(_run_test(
        "VERIFIED + code 6204420000 (clean, no markers) → VERIFIED",
        _make_classify("6204420000", reasoning="Женские брюки из хлопка. Код 6204 — жакеты/брюки/платья. Хлопок >50% → .42."),
        _make_verify("VERIFIED", comment="Match: Classifier + Verifier: 6204420000"),
        expected_status="VERIFIED",
        expected_return=False,
    ))

    # 6. VERIFIED + new Russian marker 'материал не указан' → CONFLICT
    results.append(_run_test(
        "VERIFIED + code 6204699000 + 'материал не указан' → CONFLICT",
        _make_classify("6204699000", reasoning="Материал не указан, по умолчанию прочие материалы."),
        _make_verify("VERIFIED", comment="Match: Classifier + Verifier: 6204699000"),
        expected_status="CONFLICT",
        expected_return=True,
    ))

    # 7. VERIFIED + 3303009000 (removed from whitelist) + uncertainty → CONFLICT
    results.append(_run_test(
        "VERIFIED + code 3303009000 (NOT in whitelist anymore) + 'по умолчанию' → CONFLICT",
        _make_classify("3303009000", reasoning="Туалетная вода, по умолчанию прочие парфюмерные изделия."),
        _make_verify("VERIFIED", comment="Match: Classifier + Verifier: 3303009000"),
        expected_status="CONFLICT",
        expected_return=True,
    ))

    passed = sum(results)
    total = len(results)
    print(f"\n{'='*40}")
    print(f"Results: {passed}/{total} PASS")
    if passed == total:
        print("All tests PASSED ✓")
    else:
        print("Some tests FAILED ✗")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
