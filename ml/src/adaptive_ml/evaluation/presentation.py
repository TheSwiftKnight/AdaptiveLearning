"""Render portable aggregate tables and figures from the published evaluation data."""

import csv
import json
from html import escape

from .bootstrap import SUPPORT_FIELDS


SCOPE = ("scenario", "k", "scope", "scope_id")
METRICS = (*SCOPE, "model_id", "metric", "statistic", "value", "reason", "valid_fold_count",
           "undefined_fold_count", *SUPPORT_FIELDS)
CI = ("ci_lower", "ci_upper", "replicate_count", "valid_replicates", "undefined_replicates", "ci_reason")
TABLES = {
    "sequential_metrics": ("Sequential metrics, by fold and difficulty", METRICS),
    "cold_start_metrics": ("Cold-start metrics, by fold, difficulty and target question", METRICS),
    "paired_comparisons": ("Sequential paired comparisons by scope", (
        *SCOPE, "left_model_id", "right_model_id", "metric", "left_value", "right_value", "delta",
        "direction", "ideal_value", "reason", "left_reason", "right_reason", *SUPPORT_FIELDS,
    )),
    "bootstrap_intervals": ("Pooled metrics and paired bootstrap confidence intervals", (
        *SCOPE, "comparison", "model_id", "reference_model_id", "reference_k", "metric", "point_estimate",
        "left_value", "right_value", "direction", "ideal_value", "reason", *CI, *SUPPORT_FIELDS,
    )),
    "calibration_intervals": ("Calibration and observed answer rate intervals", (
        *SCOPE, "model_id", "bin_id", "lower_bound", "upper_bound", "interval_closure", "count", "child_count",
        "positive_count", "mean_predicted_probability", "observed_positive_rate", *CI,
    )),
    "probability_histogram": ("Predicted probability distribution", (
        *SCOPE, "model_id", "bin_id", "lower_bound", "upper_bound", "interval_closure", "count", "row_count",
    )),
}
COLORS = ("#11617b", "#b74431", "#4c732e", "#8951a0", "#9b5909", "#284bb1")
X0, Y0, WIDTH, HEIGHT = 65, 325, 460, 265


def _display(value):
    return "NA" if value is None else escape(str(value))


def _html_table(columns, rows):
    header = "".join(f'<th scope="col">{column.replace("_", " ")}</th>' for column in columns)
    body = "".join("<tr>" + "".join(f"<td>{_display(row[column])}</td>" for column in columns) + "</tr>"
                   for row in rows)
    return f'<div class="scroll"><table><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table></div>'


def _line(x1, y1, x2, y2, color="#596571", extra=""):
    return f'<line x1="{x1:.3f}" y1="{y1:.3f}" x2="{x2:.3f}" y2="{y2:.3f}" stroke="{color}" {extra}/>'


def _label(x, y, value, *, anchor="start", color="#172635"):
    return (f'<text x="{x:.3f}" y="{y:.3f}" text-anchor="{anchor}" fill="{color}">'
            f'{escape(str(value))}</text>')


def _dot(x, y, value, color):
    return (f'<circle cx="{x:.3f}" cy="{y:.3f}" r="4" fill="{color}">'
            f'<title>{escape(value)}</title></circle>')


def _svg(title, body, *, width=810, height=390):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img" '
            f'aria-labelledby="title" font-family="sans-serif" font-size="13">'
            f'<title id="title">{escape(title)}</title><rect width="100%" height="100%" fill="white"/>'
            f'{_label(24, 30, title)}{"".join(body)}</svg>\n')


def _axes(y_label, maximum=1):
    yield _label(X0, 52, y_label)
    yield _label(X0 + WIDTH / 2, Y0 + 43, "Predicted probability", anchor="middle")
    for tick in range(6):
        x, y = X0 + WIDTH * tick / 5, Y0 - HEIGHT * tick / 5
        yield _line(X0, y, X0 + WIDTH, y, "#d5dce1")
        yield _label(x, Y0 + 20, f"{tick / 5:.1f}", anchor="middle")
        yield _label(X0 - 10, y + 4, f"{maximum * tick / 5:g}", anchor="end")


def _calibration(title, rows, models):
    body = list(_axes("Observed positive rate"))
    body.append(_line(X0, Y0, X0 + WIDTH, Y0 - HEIGHT, extra='stroke-dasharray="4 4"'))
    for index, model in enumerate(models):
        color = COLORS[index % len(COLORS)]
        body.append(_label(X0 + WIDTH + 20, 75 + index * 22, model, color=color))
        for row in rows:
            if row["model_id"] != model:
                continue
            p, rate = row["mean_predicted_probability"], row["observed_positive_rate"]
            x, y = X0 + WIDTH * p, Y0 - HEIGHT * rate
            low, high = row["ci_lower"], row["ci_upper"]
            if low is not None:
                body.append(_line(x, Y0 - HEIGHT * low, x, Y0 - HEIGHT * high, color, 'stroke-width="2"'))
            title_text = (f"{model}, bin {row['bin_id']}, n={row['count']}; predicted {p}; observed {rate}; "
                          f"95% CI [{low}, {high}]; valid replicates {row['valid_replicates']}")
            body.append(_dot(x, y, title_text, color))
    if not rows:
        body.append(_label(X0 + 14, Y0 - 17, "No observations"))
    return _svg(title, body)


def _histogram(title, rows):
    maximum = max(1, *(row["count"] for row in rows))
    body = list(_axes("Held-out responses", maximum))
    for row in rows:
        low, high, count = row["lower_bound"], row["upper_bound"], row["count"]
        height = HEIGHT * count / maximum
        body.append(f'<rect x="{X0 + WIDTH * low:.3f}" y="{Y0 - height:.3f}" '
                    f'width="{WIDTH * (high - low) - 1:.3f}" height="{height:.3f}" fill="{COLORS[0]}">'
                    f'<title>{low} to {high}, {count} responses</title></rect>')
    return _svg(title, body, width=560)


def _brier_figure(title, rows):
    values = [row[key] for row in rows for key in ("point_estimate", "ci_lower", "ci_upper") if row[key] is not None]
    low, high = min([0, *values]), max([0, *values])
    span = high - low or 1

    def x(value):
        return 325 + (value - low) * 400 / span

    bottom = 63 + len(rows) * 24
    body = [_line(x(0), 48, x(0), bottom)]
    for index, row in enumerate(rows):
        y = 62 + index * 24
        label = row["model_id"]
        if row["comparison"] == "model_pair":
            label += f" minus {row['reference_model_id']}"
        if row["k"] is not None:
            label += f" (k={row['k']})"
        body.append(_label(24, y + 4, label))
        point, lower, upper = (row[key] for key in ("point_estimate", "ci_lower", "ci_upper"))
        if lower is not None:
            body.append(_line(x(lower), y, x(upper), y, COLORS[0], 'stroke-width="2"'))
        if point is not None:
            body.append(_dot(x(point), y, f"{label}: {point}; 95% CI [{lower}, {upper}]", COLORS[0]))
        else:
            body.append(_label(x(0) + 5, y + 4, "NA"))
    for index in range(5):
        value = low + span * index / 4
        body.append(_label(x(value), bottom + 19, f"{value:.3f}", anchor="middle"))
    return _svg(title, body, height=bottom + 38)


def _write_figures(destination, tables, models):
    figures = {}
    if "calibration_intervals" in tables:
        calibration = tables["calibration_intervals"]
        pooled = [row for row in calibration if row["scope"] == "pooled"]
        for model in models:
            title = f"Calibration · {model}"
            figures[f"calibration-{model}"] = title, _calibration(title, [r for r in pooled if r["model_id"] == model], [model])
            title = f"Predicted probability distribution · {model}"
            hist = [row for row in tables["probability_histogram"] if row["scope"] == "pooled" and row["model_id"] == model]
            figures[f"distribution-{model}"] = title, _histogram(title, hist)
        title = "Sequential calibration · All evaluated models"
        figures["calibration-pooled"] = title, _calibration(title, pooled, models)
        for level in range(1, 6):
            title = f"Sequential calibration · Difficulty {level}"
            group = [row for row in calibration if row["scope"] == "level" and row["scope_id"] == level]
            figures[f"calibration-level-{level}"] = title, _calibration(title, group, models)
    brier = [row for row in tables["bootstrap_intervals"] if row["metric"] == "brier_score"]
    for name, title, scenario, comparison in (
        ("sequential-brier", "Sequential model comparison · Brier score", "sequential", "model_metric"),
        ("paired-brier", "Sequential paired differences · Brier score", "sequential", "model_pair"),
        ("cold-start-brier", "Cold-start by prefix length · Brier score", "cold-start", "model_metric"),
    ):
        group = [row for row in brier if (row["scenario"], row["comparison"]) == (scenario, comparison)]
        if group:
            figures[name] = title, _brier_figure(title, group)
    paths = []
    for name, (title, svg) in figures.items():
        relative = f"figures/{name}.svg"
        (destination / relative).write_text(svg, encoding="utf-8", newline="\n")
        paths.append((relative, title))
    return paths


def _report_details(report, config, identity):
    dataset, training = identity["dataset"], identity["training"]
    return {
        "Data source": dataset["source_kind"], "Bank version": dataset["bank_version"],
        "Metadata mode": dataset["metadata_mode"], "Feature schema": dataset["feature_schema_version"],
        "Validation policy": dataset["validation_policy_version"],
        "Feature dataset fingerprint": dataset["feature_dataset_fingerprint"],
        "Split fingerprint": identity["split"]["split_fingerprint"],
        "Training config version": report["training_config_version"],
        "Training seed": report["training_seed"],
        "Evaluated model settings": json.dumps(report["training_settings"], sort_keys=True),
        "Training config fingerprint": training["configuration_fingerprint"],
        "Evaluation config fingerprint": identity["evaluation_configuration_fingerprint"],
        "Evaluation implementation": identity["implementation_version"],
        "Evaluation config version": config["schema_version"],
        "Report version": report["presentation"]["version"],
        "Dependency versions": json.dumps(identity["dependency_versions"], sort_keys=True),
        "Training fingerprint": training["training_run_fingerprint"],
        "Evaluation fingerprint": report["evaluation_run_fingerprint"],
        "Evaluation mode": report["mode"], "Evaluation profile": report["evaluation_profile"],
        "Training budget": report["training_budget"], "Purpose": config["purpose"],
        "Outer folds": report["outer_fold_count"], "Evaluated models": ", ".join(report["model_ids"]),
        "Bootstrap": (f'{config["bootstrap_policy"]["replicates"]} child-level draws with replacement, '
                      f'seed {config["bootstrap_policy"]["seed"]}, 95% percentile intervals'),
        "Formal evaluation eligible": report["formal_evaluation_eligible"],
        "Eligibility reasons": ", ".join(report["eligibility_reasons"]),
        **{key.replace("_", " ").capitalize(): value for key, value in report["support"].items()},
    }


def write_presentation(stage, table_metadata, identity):
    """Read only the canonical aggregate inputs and write the shareable bundle."""
    destination = stage / "report"
    (destination / "tables").mkdir(parents=True)
    (destination / "figures").mkdir()
    report = json.loads((stage / "evaluation_report.json").read_bytes())
    config = json.loads((stage / "evaluation_config.json").read_bytes())
    details = _report_details(report, config, identity)
    summary_csv = "tables/data_summary.csv"
    with (destination / summary_csv).open("w", encoding="utf-8", newline="") as stream:
        summary_writer = csv.writer(stream, lineterminator="\n")
        summary_writer.writerow(("field", "value"))
        summary_writer.writerows(details.items())
    tables, blocks, output = {}, [], [summary_csv]
    for name, (title, columns) in TABLES.items():
        file = f"{name}.jsonl"
        if file not in table_metadata:
            continue
        with (stage / file).open(encoding="utf-8") as stream:
            rows = [{column: row[column] for column in columns} for row in map(json.loads, stream)]
        tables[name] = rows
        relative = f"tables/{name}.csv"
        with (destination / relative).open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        output.append(relative)
        compact = tuple(column for column in columns if column != "scope_id" or name != "bootstrap_intervals")
        body = _html_table(compact, rows) if rows else "<p>No requested comparisons.</p>"
        blocks.append(f'<section id="{name}"><h2>{title}</h2><p><a href="{relative}">Download CSV</a></p>'
                      f'<details><summary>View table ({len(rows):,} rows)</summary>{body}</details></section>')
    figure_paths = _write_figures(destination, tables, report["model_ids"])
    output.extend(path for path, _ in figure_paths)
    figures = "".join(f'<figure><img src="{path}" alt="{escape(title)}" loading="lazy">'
                      f'<figcaption><a href="{path}">{escape(title)} (SVG)</a></figcaption></figure>'
                      for path, title in figure_paths)
    pooled = [row for row in tables["bootstrap_intervals"] if row["comparison"] == "model_metric"]
    overview = _html_table(("scenario", "k", "model_id", "metric", "point_estimate", "ci_lower", "ci_upper",
                            "valid_replicates", "reason", "ci_reason", *SUPPORT_FIELDS), pooled)
    description = "".join(f"<dt>{key}</dt><dd>{_display(value)}</dd>" for key, value in details.items())
    document = f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>T7 Model Evaluation</title>
<style>
body {{font: 15px/1.5 system-ui,sans-serif; color:#172635; max-width:1180px; margin:2rem auto; padding:0 1rem}}
a {{color:#095573}} h1,h2 {{line-height:1.2}} dl {{display:grid; grid-template-columns:max-content 1fr; gap:.25rem 1rem}}
dd {{margin:0; overflow-wrap:anywhere}} .scroll {{overflow:auto; max-height:32rem; border:1px solid #d5dce1}}
table {{border-collapse:collapse; text-align:left; font-variant-numeric:tabular-nums}} td,th {{padding:.35rem .65rem; white-space:nowrap}}
th {{position:sticky; top:0; background:#e9f0f4}} tr:nth-child(even) {{background:#f5f8fa}}
figure {{margin:0; border:1px solid #d5dce1; padding:.5rem}} img {{display:block; width:100%}}
.figures {{display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,480px),1fr)); gap:1rem}}
</style><body><main><h1>T7 Model Evaluation</h1>
<nav aria-label="Report sections"><a href="#pooled">Pooled comparison</a> · <a href="#figures">Figures</a> ·
<a href="#tables">Detailed tables</a> · <a href="#interpretation">Interpretation</a></nav>
<h2>Data and experiment</h2><p><a href="{summary_csv}">Download data and experiment summary CSV</a></p>
<dl>{description}</dl>
<h2 id="pooled">Pooled model comparison</h2>{overview}
<h2 id="figures">Figures</h2><div class="figures">{figures}</div>
<h2 id="tables">Detailed tables</h2>{''.join(blocks)}
<h2 id="interpretation">Interpretation</h2>
<ul><li>Sequential uses held-out predictions with history updated each question. Cold-start uses fixed k=0, 3 or 5
same-session answers and evaluates the same Q6–Q10 targets at every k.</li>
<li>Paired differences subtract the reference on the same resampled children. Prefix comparisons subtract the shorter
prefix. Lower Brier, Log Loss and ECE are preferable. AUC and Accuracy are higher-is-better. Calibration intercept and
slope have ideals of 0 and 1. Differences between calibration coefficients are on their original scales.</li>
<li>NA indicates an undefined or inapplicable field. Reasons identify undefined estimates. Empty CSV cells represent
missing values. Intervals use the defined replicates, with counts shown. Reliability intervals keep the original bin
boundaries and re-estimate the observed positive rate; pooled ECE re-bins each resample.</li>
<li>Intervals are conditional on existing held-out fits and include sampling variation across children. They omit
retraining, model selection and multiplicity adjustment. Smoke intervals have limited resampling resolution.
Formal research comparison and external validation remain pending.</li></ul></main></body></html>
"""
    (destination / "index.html").write_text(document, encoding="utf-8", newline="\n")
    return [f"report/{path}" for path in ["index.html", *output]]
