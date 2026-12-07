"""Resolve model projections of the complete T4 feature schema."""

from dataclasses import dataclass

from ..features.schema import dataset_feature_names, feature_names


def _columns(values, allowed, field):
    if type(values) is not list or not values or any(type(name) is not str for name in values):
        raise ValueError(f"{field} must be a nonempty array of feature names")
    names = set(values)
    if len(names) != len(values) or not names.issubset(allowed):
        raise ValueError(f"{field} contains duplicate or unknown feature names")
    return names


@dataclass(frozen=True)
class FeatureProjection:
    names: tuple[str, ...]

    def project(self, features):
        """Select columns in T4 order and preserve its missing values."""
        return tuple(features[name] for name in self.names)


def resolve_projection(document):
    if type(document) is not dict:
        raise ValueError("Expected a feature set object")
    kind = document.get("kind")
    ordered = dataset_feature_names()
    if kind in ("static", "optimized") and document.keys() == {"kind"}:
        return FeatureProjection(feature_names(kind))
    if kind == "custom" and document.keys() == {"kind", "columns"}:
        names = _columns(document["columns"], ordered, "columns")
    elif kind == "ablation" and document.keys() == {"kind", "base", "drop"}:
        base = document["base"]
        if base not in ("static", "optimized"):
            raise ValueError("Ablation base must be static or optimized")
        names = set(feature_names(base)) - _columns(document["drop"], feature_names(base), "drop")
        if not names:
            raise ValueError("Ablation must retain at least one feature")
    else:
        raise ValueError("Unknown feature set kind or fields")
    return FeatureProjection(tuple(name for name in ordered if name in names))
