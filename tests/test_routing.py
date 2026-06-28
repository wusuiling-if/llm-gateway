import pytest

from src.routing_engine import RoutingEngine
from src.channel_manager import Channel


def make_channel(provider="test", weight=10, priority=1, models=None):
    return Channel(
        provider=provider,
        base_url="http://test",
        key="key",
        weight=weight,
        priority=priority,
        models=models or [],
    )


class TestRoutingEngine:
    def test_empty_channels(self):
        assert RoutingEngine.select_channels([]) == []

    def test_single_channel(self):
        ch = make_channel()
        result = RoutingEngine.select_channels([ch])
        assert result == [ch]

    def test_priority_ordering(self):
        high = make_channel(provider="high", priority=1)
        low = make_channel(provider="low", priority=5)
        result = RoutingEngine.select_channels([low, high])
        assert result[0].priority <= result[1].priority

    def test_same_priority_weighted_shuffle(self):
        channels = [make_channel(provider=f"ch{i}", weight=1) for i in range(10)]
        results = []
        for _ in range(20):
            ordered = RoutingEngine.select_channels(channels)
            results.append(ordered[0].provider)

        unique_first = len(set(results[:10]))
        assert unique_first >= 2, "Weighted shuffle should produce variety"

    def test_multiple_priorities_grouped(self):
        ch1 = make_channel(provider="p1-a", priority=1, weight=100)
        ch2 = make_channel(provider="p1-b", priority=1, weight=1)
        ch3 = make_channel(provider="p2-a", priority=2)
        ch4 = make_channel(provider="p2-b", priority=2)

        result = RoutingEngine.select_channels([ch4, ch3, ch2, ch1])
        assert len(result) == 4
        assert result[0].priority == 1
        assert result[1].priority == 1
        assert result[2].priority == 2
        assert result[3].priority == 2
