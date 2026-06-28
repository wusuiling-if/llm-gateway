from __future__ import annotations

import random
from itertools import groupby

from src.channel_manager import Channel


class RoutingEngine:
    @staticmethod
    def select_channels(channels: list[Channel]) -> list[Channel]:
        """Sort and shuffle channels by priority+weight. Returns an ordered list
        to try in sequence (failover within same priority, then fall to next priority)."""
        if not channels:
            return []

        by_priority = sorted(channels, key=lambda c: c.priority)
        result: list[Channel] = []
        for priority, group in groupby(by_priority, key=lambda c: c.priority):
            group_list = list(group)
            if len(group_list) == 1:
                result.append(group_list[0])
            else:
                result.extend(RoutingEngine._weighted_shuffle(group_list))
        return result

    @staticmethod
    def _weighted_shuffle(channels: list[Channel]) -> list[Channel]:
        """Weighted random shuffle — higher weight = more likely to be first."""
        pool = list(channels)
        shuffled = []
        while pool:
            total_weight = sum(ch.weight for ch in pool)
            if total_weight == 0:
                shuffled.extend(pool)
                break
            r = random.uniform(0, total_weight)
            cumulative = 0.0
            for i, ch in enumerate(pool):
                cumulative += ch.weight
                if r <= cumulative:
                    shuffled.append(pool.pop(i))
                    break
        return shuffled
