import pytest

from app.services.rate_limit import SlidingWindowRateLimiter


class FakeClock:
    """Relógio controlado pelo teste: nada de time.sleep()."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock():
    return FakeClock()


def test_allows_until_limit_then_blocks(clock):
    limiter = SlidingWindowRateLimiter(limit=3, window_seconds=60, clock=clock)
    assert [limiter.hit("ip") for _ in range(3)] == [None, None, None]
    assert limiter.hit("ip") == pytest.approx(60)


def test_window_slides(clock):
    limiter = SlidingWindowRateLimiter(limit=2, window_seconds=60, clock=clock)
    limiter.hit("ip")
    clock.now += 30
    limiter.hit("ip")
    clock.now += 20
    assert limiter.hit("ip") == pytest.approx(10)  # a 1ª requisição expira em 10 s
    clock.now += 10
    assert limiter.hit("ip") is None


def test_clients_are_independent(clock):
    limiter = SlidingWindowRateLimiter(limit=1, clock=clock)
    assert limiter.hit("a") is None
    assert limiter.hit("b") is None
    assert limiter.hit("a") is not None


def test_blocked_requests_do_not_extend_the_block(clock):
    limiter = SlidingWindowRateLimiter(limit=1, window_seconds=60, clock=clock)
    limiter.hit("ip")
    for _ in range(5):
        limiter.hit("ip")
    clock.now += 60
    assert limiter.hit("ip") is None


def test_retry_after_header_rounds_up():
    assert SlidingWindowRateLimiter.retry_after_header(0.2) == "1"
    assert SlidingWindowRateLimiter.retry_after_header(9.1) == "10"


def test_invalid_limit():
    with pytest.raises(ValueError):
        SlidingWindowRateLimiter(limit=0)
