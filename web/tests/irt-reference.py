"""Independent standard-library reference for the frontend's EAP parity test."""

import json
import math
import sys


def eap(observations):
    grid = [i / 10 for i in range(-80, 81)]
    weights = []
    for theta in grid:
        weight = math.exp(-theta * theta / 2)
        for item in observations:
            chance = 1 / item["optionCount"]
            p = chance + (1 - chance) / (1 + math.exp(item["difficulty"] - theta))
            weight *= p if item["correct"] else 1 - p
        weights.append(weight)

    total = sum(weights)
    mean = sum(theta * weight for theta, weight in zip(grid, weights)) / total
    variance = sum((theta - mean) ** 2 * weight for theta, weight in zip(grid, weights)) / total
    return {"theta": mean, "se": math.sqrt(variance)}


print(json.dumps([eap(history) for history in json.load(sys.stdin)]))
