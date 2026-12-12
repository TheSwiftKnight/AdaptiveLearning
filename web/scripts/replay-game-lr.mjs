// Verify the browser-readable LR model against same-version Python vectors.
// Usage: node ml/scripts/replay-game-lr.mjs game-lr.json vectors.json
import fs from 'node:fs';

const [modelPath, vectorsPath] = process.argv.slice(2);
if (!modelPath || !vectorsPath) throw new Error('Supply game-lr.json and vectors.json');
const model = JSON.parse(fs.readFileSync(modelPath, 'utf8'));
const vectors = JSON.parse(fs.readFileSync(vectorsPath, 'utf8'));
if (model.schema_version !== 'game-logistic-regression-v1' ||
    model.model_version !== vectors.bundle.model_version || model.bank_version !== vectors.bundle.bank_version)
  throw new Error('Model/vector version mismatch');
const metadata = vectors.models.logistic_regression;
if (JSON.stringify(model.ordered_feature_names) !== JSON.stringify(metadata.ordered_feature_names))
  throw new Error('Feature order mismatch');
const dimension = model.ordered_feature_names.length;
for (const key of ['imputer_statistics', 'scaler_mean', 'scaler_scale', 'coefficients']) {
  if (model[key].length !== dimension || !model[key].every(Number.isFinite))
    throw new Error(`Invalid model parameter: ${key}`);
}
if (!Number.isFinite(model.intercept) || model.scaler_scale.some(x => x <= 0))
  throw new Error('Invalid intercept or scale');
function predict(values) {
  if (values.length !== dimension) throw new Error('Feature dimension mismatch');
  let z = model.intercept;
  for (let i = 0; i < dimension; i++) {
    const value = values[i] === null ? model.imputer_statistics[i] : values[i];
    if (typeof value !== 'number' || !Number.isFinite(value)) throw new Error('Invalid feature');
    z += (value - model.scaler_mean[i]) / model.scaler_scale[i] * model.coefficients[i];
  }
  return z >= 0 ? 1 / (1 + Math.exp(-z)) : Math.exp(z) / (1 + Math.exp(z));
}
let count = 0, maxDifference = 0;
for (const [name, test] of Object.entries(vectors.cases)) {
  const expected = test.expected_by_model.logistic_regression;
  const rows = test.inputs_by_model.logistic_regression;
  if (rows.length !== expected.predictions.length || expected.model_version !== model.model_version)
    throw new Error(`Invalid vector case ${name}`);
  for (let i = 0; i < rows.length; i++) {
    if (rows[i].question_id !== expected.predictions[i].question_id) throw new Error('Question order mismatch');
    const difference = Math.abs(predict(rows[i].values) - expected.predictions[i].p_correct);
    if (!Number.isFinite(difference) || difference > metadata.tolerances.cross_language_atol)
      throw new Error(`Prediction mismatch: ${name}/${i}: ${difference}`);
    maxDifference = Math.max(maxDifference, difference);
    count++;
  }
}
if (count === 0) throw new Error('No vector predictions');
console.log(JSON.stringify({status: 'passed', predictions: count, max_abs_difference: maxDifference}));
