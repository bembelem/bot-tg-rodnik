from rodnik.api.rate_limit import RegistrationLimiter


def test_limits_failed_attempts_per_participant_and_event():
    now = [100.0]
    limiter = RegistrationLimiter(lambda: now[0])

    for _ in range(5):
        reservation, retry = limiter.reserve("user", 10, "child-a")
        assert reservation is not None
        assert retry == 0

    reservation, retry = limiter.reserve("user", 10, "child-a")
    assert reservation is None
    assert retry == 600

    # Другой ребенок того же родителя не блокируется лимитом конкретного участника.
    reservation, retry = limiter.reserve("user", 10, "child-b")
    assert reservation is not None
    assert retry == 0


def test_successful_attempt_is_removed_from_limiter():
    limiter = RegistrationLimiter(lambda: 100.0)
    reservation, _ = limiter.reserve("user", 10, "child")
    limiter.success(reservation)

    for _ in range(5):
        next_reservation, retry = limiter.reserve("user", 10, "child")
        assert next_reservation is not None
        assert retry == 0
