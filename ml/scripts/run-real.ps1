<#
.SYNOPSIS
Run local ingestion through Sequential and Cold-start engineering evaluation on a Firebase export.
.PARAMETER InputPath
Required local JSON export. Relative paths are resolved from the invoking directory.
.PARAMETER Format
Ingest format: auto (default), root, sessions, or single.
.PARAMETER Manifest
Optional provenance manifest for this input.
.PARAMETER SessionId
Optional session key for a single-session export.
.PARAMETER Budget
Full (default) or smoke training and evaluation. SplitMode controls folds separately.
.PARAMETER SplitMode
Formal (default) uses five folds. Select smoke explicitly to permit the CLI's small-sample policy.
.PARAMETER Purpose
Engineering (default). Research is blocked while the T7 protocol awaits approval.
.PARAMETER Fixture
Process a declared test fixture with fixture provenance. Engineering only.
.PARAMETER OutputDir
New local run directory under an existing parent. Defaults to data/report/real/.
.PARAMETER Stage
Baseline (default), Experiment, FinalTuning, or Delivery. Each stage uses a new run directory.
.PARAMETER ExperimentConfig
T10 config used for Experiment, FinalTuning and Delivery.
.PARAMETER BaselineRun
Reuse a previous run's T4, T5 and matching T6 Baseline for Experiment.
.PARAMETER ExperimentRun
Accepted Experiment run used for FinalTuning or Delivery.
.PARAMETER Models
Manually selected model IDs for FinalTuning.
.PARAMETER FinalTuningRun
Accepted FinalTuning run for Delivery.
.PARAMETER ApprovalPath
Explicit human approval document for Delivery.
.PARAMETER ApprovalFingerprint
Canonical approval fingerprint obtained from the trusted human approval record.
.EXAMPLE
.\ml\scripts\run-real.ps1 -InputPath 'C:\local data\firebase-export.json' -Format root
#>
param(
    [string]$InputPath,
    [ValidateSet('auto','root','sessions','single')][string]$Format = 'auto',
    [string]$Manifest, [string]$SessionId,
    [ValidateSet('full','smoke')][string]$Budget = 'full',
    [ValidateSet('formal','smoke')][string]$SplitMode = 'formal',
    [ValidateSet('engineering','research')][string]$Purpose = 'engineering',
    [switch]$Fixture, [string]$OutputDir, [switch]$Help,
    [ValidateSet('Baseline','Experiment','FinalTuning','Delivery')][string]$Stage = 'Baseline',
    [string]$ExperimentConfig, [string]$BaselineRun, [string]$ExperimentRun, [string[]]$Models,
    [string]$FinalTuningRun, [string]$ApprovalPath, [string]$ApprovalFingerprint
)

if ($Help) { Get-Help $PSCommandPath -Detailed; exit 0 }
. "$PSScriptRoot/_common.ps1"
$caller = Get-Location
$source = if ($Fixture) { 'fixture' } else { 'real' }
$budgetName = $Budget.ToLowerInvariant()
$selectedStage = $Stage

if ($Stage -ne 'Baseline' -and !$ExperimentConfig) { throw 'The selected stage requires -ExperimentConfig.' }
if ($BaselineRun -and ($Stage -ne 'Experiment' -or $InputPath -or $Manifest -or $SessionId)) {
    throw '-BaselineRun is for Experiment and cannot be combined with new ingestion inputs.'
}
if ($Stage -in @('FinalTuning','Delivery') -and (!$ExperimentRun -or $InputPath -or $Manifest -or $SessionId)) {
    throw 'FinalTuning and Delivery require -ExperimentRun and reuse its existing ingestion artifacts.'
}
if ($Stage -eq 'FinalTuning' -and !$Models) { throw 'FinalTuning requires manually selected -Models.' }
if ($Stage -eq 'Delivery' -and (!$FinalTuningRun -or !$ApprovalPath -or $ApprovalFingerprint -cnotmatch '^[0-9a-f]{64}$')) {
    throw 'Delivery requires -FinalTuningRun, -ApprovalPath and the trusted -ApprovalFingerprint.'
}
if ($Stage -eq 'Delivery' -and !$Fixture -and $Purpose -ne 'research') {
    throw 'Delivery for real data requires -Purpose research and remains subject to the Research Gate.'
}
foreach ($name in 'ExperimentConfig', 'BaselineRun', 'ExperimentRun', 'FinalTuningRun', 'ApprovalPath') {
    $path = Get-Variable -Name $name -ValueOnly
    if ($path) {
        $resolved = (Resolve-Path -LiteralPath $path).ProviderPath
        Assert-PlainPath $resolved
        Set-Variable -Name $name -Value $resolved
    }
}

function Get-RealExperimentInputs {
    $receipt = Read-Artifact "$ExperimentRun/experiment-inputs.json"
    if ($receipt.source_kind -cne $source -or $receipt.configuration_fingerprint -cne $t10.configuration_fingerprint) {
        throw 'Experiment source or configuration does not match the requested operation.'
    }
    Assert-PlainPath $receipt.data_root
    Assert-PlainPath "$ExperimentRun/experiment/comparison"
    $featureReport = Read-Artifact "$($receipt.data_root)/features/feature_report.json"
    if ($featureReport.source_kind -cne $source) { throw 'Reused T4 source kind does not match this Real invocation.' }
    $receipt
}

if ($Stage -in @('FinalTuning','Delivery')) {
    $stages = @('Environment', 'Dependencies', 'Experiment-Config', 'Reuse-Experiment')
    if ($Stage -eq 'FinalTuning') { $stages += @('Final-Tuning', 'Approval-Request') }
    else { $stages += @('Approved-Refit', 'Approved-Vectors', 'Verify-Approved-Inference') }
    exit (Invoke-Run "run-real $Stage" $source $Purpose $Stage $OutputDir $stages {
        if ($selectedStage -eq 'FinalTuning' -and $Purpose -eq 'research') {
            $run.Overall = 'BLOCKED'
            throw 'Research-Gate: T7 research protocol is pending team decisions.'
        }
        Confirm-Environment
        $t10 = Read-T10Config $ExperimentConfig
        Invoke-Step 'Reuse-Experiment' {
            $null = Get-RealExperimentInputs
        }
        $binding = Get-RealExperimentInputs
        $comparison = "$ExperimentRun/experiment/comparison"
        $receipt = Read-Artifact "$ExperimentRun/logs/Compare-Experiment.log"
        $features = "$($binding.data_root)/features"
        if ($selectedStage -eq 'FinalTuning') {
            Invoke-T10Final $ExperimentConfig $features $comparison $receipt.comparison_fingerprint $run.Directory $Models
            $run.Summary.Add('Awaiting a human approval record and its independently obtained fingerprint for Delivery.')
        } else {
            $finalReceipt = Read-Artifact "$FinalTuningRun/logs/Final-Tuning.log"
            if ($finalReceipt.comparison -cne $receipt.comparison_fingerprint) {
                throw 'Final Tuning receipt does not match the selected Experiment comparison.'
            }
            $bundle = "$($run.Directory)/v2-bundle"
            try {
                Invoke-Cli 'Approved-Refit' (Get-T10RefitArgs $ExperimentConfig $features $comparison `
                    "$FinalTuningRun/final" $ApprovalPath $ApprovalFingerprint $bundle $Purpose)
            } catch {
                $log = "$($run.Logs)/Approved-Refit.log"
                if (Test-Path -LiteralPath $log -PathType Leaf) {
                    if ((Get-Content -LiteralPath $log -Raw) -match 'Research Refit (policy and release remain pending|requires eligible current real)') {
                        $run.Overall = 'BLOCKED'
                    }
                }
                throw
            }
            $version = (Read-Artifact "$($run.Logs)/Approved-Refit.log").model_version
            $vectors = "$($run.Directory)/v2-vectors.json"
            Invoke-T10Vectors $bundle $vectors $version
            Invoke-Step 'Verify-Approved-Inference' {
                Invoke-Logged 'Verify-Approved-Inference' python @('ml/scripts/_verify-pipeline.py', 'approved-inference',
                    $bundle, $vectors, "$($run.Logs)/Approved-Refit.log")
                Add-LogSummary 'Verify-Approved-Inference'
            }
        }
    } 'real' "-$($Stage.ToLowerInvariant())" $null @($ExperimentConfig, $ExperimentRun, $FinalTuningRun, $ApprovalPath))
}

$experimentStages = @(if ($Stage -eq 'Experiment') { 'Experiment-Config'; 'Reuse-Baseline'; 'Nested-Training'; 'Compare-Experiment'; 'Verify-Experiment' })

exit (Invoke-Run 'run-real' $source $Purpose "$budgetName / $SplitMode split" $OutputDir (@(
    'Research-Gate', 'Inputs', 'Export', 'Environment', 'Dependencies', 'Ingest', 'Validate',
    'Eligibility', 'Features', 'Split', "Train-$budgetName", "Evaluate-$budgetName", "Verify-$budgetName"
) + $experimentStages) {
    $run.Summary.Add("Input source: local $source JSON ($Format format); provenance manifest supplied: $([bool]$Manifest)")
    $run.Summary.Add('Formal research evaluation eligible: False (T7 research protocol pending team decisions)')
    if ($Purpose -eq 'research') {
        $run.Overall = 'BLOCKED'
        throw 'Research-Gate: T7 research protocol is pending team decisions.'
    }
    $run.Stages['Research-Gate'] = 'SKIPPED (engineering purpose)'
    Confirm-PipelineFiles @($budgetName) -Verify
    if ($selectedStage -eq 'Experiment') {
        Confirm-Environment
        $t10 = Read-T10Config $ExperimentConfig
        if ($t10.resolved_config.baseline.training.budget -cne $budgetName -or
            ($SplitMode -eq 'formal' -and $t10.resolved_config.tuning.split.outer_folds -ne 5)) {
            throw 'Experiment config does not match -Budget or formal split policy.'
        }
        $run.Stages["Evaluate-$budgetName"] = 'SKIPPED (covered by comparison)'
        $run.Stages["Verify-$budgetName"] = 'SKIPPED (covered by comparison)'
        if ($BaselineRun) {
            Invoke-Step 'Reuse-Baseline' {
                $featureReport = Read-Artifact "$BaselineRun/features/feature_report.json"
                if ($featureReport.source_kind -cne $source) { throw 'Reused Baseline source kind does not match this Real invocation.' }
                foreach ($step in 'Export', 'Ingest', 'Validate', 'Eligibility', 'Features', 'Split', "Train-$budgetName") {
                    $run.Stages[$step] = 'SKIPPED (reused Baseline run)'
                }
            }
        } else { $run.Stages['Reuse-Baseline'] = 'SKIPPED (new input)' }
    }
    $paths = @{}
    if (!$BaselineRun) {
    Invoke-Step 'Export' {
        if (!$InputPath) { throw 'Export: supply -InputPath to a local JSON file.' }
        Push-Location -LiteralPath $caller.Path
        try {
            foreach ($item in @{ Input = $InputPath; Manifest = $Manifest }.GetEnumerator()) {
                if (!$item.Value) { continue }
                try {
                    Assert-InputFile $item.Value $item.Key
                    $paths[$item.Key] = (Resolve-Path -LiteralPath $item.Value).ProviderPath
                    if (!(Get-Item -LiteralPath $paths[$item.Key] -ErrorAction Stop).PSIsContainer -and
                        [IO.File]::Exists($paths[$item.Key])) { continue }
                } catch {}
                throw "Export: $($item.Key) must be an existing local file."
            }
        } finally { Pop-Location }
    }
    if ($selectedStage -eq 'Baseline') { Confirm-Environment }
    $out = $run.Directory
    $arguments = @('ingest', '--source-kind', $source, '--format', $Format.ToLowerInvariant(), '--input', $paths.Input, '--out', "$out/raw")
    if ($Manifest) { $arguments += @('--manifest', $paths.Manifest) }
    if ($SessionId) { $arguments += @('--session-id', $SessionId) }
    Invoke-Cli 'Ingest' $arguments
    Invoke-Cli 'Validate' @('validate', '--input', "$out/raw", '--out', "$out/clean")
    $quality = Read-Validation
    Invoke-Step 'Eligibility' {
        if ($source -eq 'real' -and !$quality.formal_round1_eligible_sessions) {
            throw 'Eligibility: no formal Round 1 eligible sessions. Review validation counts and local T3 artifacts.'
        }
        if ($source -eq 'fixture' -and !$quality.round1_eligible_sessions) {
            throw 'Eligibility: no Round 1 eligible fixture sessions. Review validation counts and local T3 artifacts.'
        }
    }
    $outerFolds = if ($selectedStage -eq 'Experiment') { $t10.resolved_config.tuning.split.outer_folds } else { 5 }
    Invoke-FeatureSplit $source $SplitMode.ToLowerInvariant() $outerFolds
    }
    if ($selectedStage -eq 'Baseline') { Invoke-ModelEvaluation $budgetName -Verify }
    else {
        $dataRoot = if ($BaselineRun) { $BaselineRun } else { $run.Directory }
        if (!$BaselineRun) { Invoke-ModelTraining $budgetName }
        $experiment = "$($run.Directory)/experiment"
        Invoke-T10Experiment $ExperimentConfig $dataRoot "$dataRoot/models-$budgetName" $experiment
        Invoke-Step 'Verify-Experiment' {
            Invoke-Logged 'Verify-Experiment' python @('ml/scripts/_verify-pipeline.py', 'experiment', $experiment,
                "$($run.Logs)/Experiment-Config.log")
            $json = @{ data_root = $dataRoot; source_kind = $source; configuration_fingerprint = $t10.configuration_fingerprint } |
                ConvertTo-Json -Compress
            [IO.File]::WriteAllText("$($run.Directory)/experiment-inputs.json", $json)
            Add-LogSummary 'Verify-Experiment'
        }
        $run.Summary.Add('Awaiting manual model selection before FinalTuning.')
    }
} 'real' "-$budgetName-$($Stage.ToLowerInvariant())" $null @($InputPath, $Manifest, $ExperimentConfig, $BaselineRun))
