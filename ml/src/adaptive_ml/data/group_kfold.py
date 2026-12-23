"""GroupKFold with a portable, explicit ordering for equally sized groups."""

import numpy as np
from sklearn.model_selection import GroupKFold
from sklearn.utils.validation import check_array


ALGORITHM = "adaptive_ml.data.group_kfold.PortableGroupKFold-v1"
LEGACY_ALGORITHM = "sklearn.model_selection.GroupKFold"


class PortableGroupKFold(GroupKFold):
    """Balance group counts; ties use descending group ID and ascending fold ID.

    GroupKFold's default quicksort leaves equal-count group order dependent on
    NumPy's platform-specific sorting implementation. Stable sorting preserves
    the ascending unique-group order before reversing to descending priority.
    The inherited split interface still validates sample lengths and fold count.
    """

    def __init__(self, n_splits=5):
        super().__init__(n_splits=n_splits, shuffle=False, random_state=None)

    def _iter_test_indices(self, X, y, groups):
        if groups is None:
            raise ValueError("The 'groups' parameter should not be None.")
        groups = check_array(groups, input_name="groups", ensure_2d=False, dtype=None)
        unique, inverse = np.unique(groups, return_inverse=True)
        if self.n_splits > len(unique):
            raise ValueError("Cannot have number of splits greater than the number of groups.")
        counts = np.bincount(inverse)
        order = np.argsort(counts, kind="stable")[::-1]
        weights = np.zeros(self.n_splits, dtype=np.int64)
        group_folds = np.empty(len(unique), dtype=np.int64)
        for group in order:
            fold = int(np.argmin(weights))
            group_folds[group] = fold
            weights[fold] += counts[group]
        assignments = group_folds[inverse]
        for fold in range(self.n_splits):
            yield np.flatnonzero(assignments == fold)
