"""Reproduce the Round 2 metrics and their 95% child-level percentile bootstrap CIs.

Run from the repository root:  python docs/ml/round2/bootstrap_ci.py
Needs numpy and scikit-learn. Reads round2_data.json and models/game-lr.json;
writes bootstrap_ci.json next to this script.

Each resample draws 30 children with replacement and keeps all ten responses of every
drawn child. The model is frozen: it is never refitted, only the metrics are recomputed.
"""
import json
from pathlib import Path

import numpy as np
from sklearn.metrics import roc_auc_score

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
N_RESAMPLES, SEED = 2000, 0
TRAIN_RATE = 650 / 700  # correct responses in the final training set (constant baseline)
TYPES = ('color', 'shape', 'size', 'hybrid', 'knowledge', 'logic')

model = json.loads((ROOT / 'models/game-lr.json').read_text(encoding='utf-8'))
sessions = json.loads((ROOT / 'round2_data.json').read_text(encoding='utf-8'))['sessions']
impute, mean, scale, coef = (np.array(model[k], float) for k in
                             ('imputer_statistics', 'scaler_mean', 'scaler_scale', 'coefficients'))


def score(session):
    """Return (correct, predicted), using only responses before each question as history."""
    rows = sorted((r for r in session['responses'] if r), key=lambda r: r['seq_num'])
    correct = np.array([r['is_correct'] for r in rows], float)
    rt = np.array([r['response_time'] for r in rows], float)
    replays = np.array([r['audio_replays'] for r in rows], float)
    predicted = []
    for i, r in enumerate(rows):
        history = ([correct[:i].mean(), correct[max(0, i - 3):i].mean(), rt[:i].mean(), replays[:i].mean()]
                   if i else [np.nan] * 4)
        x = np.array([session['age_month'], r['question_difficulty'], r['n_options'], r['seq_num'],
                      *(r['question_type'] == t for t in TYPES), i, *history], float)
        x = np.where(np.isnan(x), impute, x)
        predicted.append(1 / (1 + np.exp(-(model['intercept'] + ((x - mean) / scale) @ coef))))
        if session['condition'] == 'B':  # must reproduce the probability logged by the game
            assert abs(predicted[-1] - r['p_predicted']) < 1e-12
    return correct, np.array(predicted)


scored = {'A': {}, 'B': {}}
for s in sessions.values():
    assert s['child_id'] not in scored[s['condition']]
    scored[s['condition']][s['child_id']] = score(s)
children = sorted(scored['A'])
assert len(children) == 30 and children == sorted(scored['B'])
yA, pA = (np.array([scored['A'][c][k] for c in children]) for k in (0, 1))
yB, pB = (np.array([scored['B'][c][k] for c in children]) for k in (0, 1))
assert yA.shape == yB.shape == (30, 10)

metrics = {
    'brier_A': lambda c: ((yA[c] - pA[c]) ** 2).mean(),
    'roc_auc_A': lambda c: roc_auc_score(yA[c].ravel(), pA[c].ravel()),
    'brier_A_minus_constant_baseline': lambda c: ((yA[c] - pA[c]) ** 2 - (yA[c] - TRAIN_RATE) ** 2).mean(),
    'accuracy_A': lambda c: yA[c].mean(),
    'accuracy_B': lambda c: yB[c].mean(),
    'mean_predicted_B': lambda c: pB[c].mean(),
    'accuracy_B_minus_A': lambda c: (yB[c] - yA[c]).mean(),
}
draws = np.random.default_rng(SEED).integers(len(children), size=(N_RESAMPLES, len(children)))
results = {}
for name, metric in metrics.items():
    low, high = np.percentile([metric(c) for c in draws], [2.5, 97.5])
    results[name] = {'estimate': float(metric(np.arange(len(children)))),
                     'ci95_low': float(low), 'ci95_high': float(high)}
    print(f"{name:34s} {results[name]['estimate']: .4f}  95% CI [{low: .4f}, {high: .4f}]")

output = {'method': 'child-level percentile bootstrap', 'children': len(children),
          'resamples': N_RESAMPLES, 'seed': SEED, 'results': results}
(HERE / 'bootstrap_ci.json').write_text(json.dumps(output, indent=2) + '\n', encoding='utf-8')
