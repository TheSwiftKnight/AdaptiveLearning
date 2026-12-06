<#
.SYNOPSIS
Generate a fresh Round 1 dataset and verify T1 through Sequential and Cold-start T7 in engineering mode.
.PARAMETER Children
Number of generated children. Defaults to 140. Formal split needs at least five.
.PARAMETER Seed
Generator seed. Defaults to 42. Training seeds come from the approved configs.
.PARAMETER Budget
Full (default), smoke, or both. Both shares the same generated data, features and five folds.
.PARAMETER SkipProtection
Skip the CLI guard checks and legal evaluation subset.
.PARAMETER SkipReproducibility
Skip byte-for-byte repeat evaluation of each selected budget.
.PARAMETER SkipGitChecks
Skip read-only verification of protected repository paths.
.PARAMETER OutputDir
New run directory under an existing parent. Defaults to data/report/synthetic/.
.PARAMETER Cleanup
Retain evaluation and acceptance evidence, then remove rebuildable data and training bundles.
.EXAMPLE
.\ml\scripts\run-synthetic.ps1 -Budget both
#>
param(
    [int]$Children = 140, [long]$Seed = 42,
    [ValidateSet('full','smoke','both')][string]$Budget = 'full',
    [switch]$SkipProtection, [switch]$SkipReproducibility, [switch]$SkipGitChecks,
    [string]$OutputDir, [switch]$Help, [switch]$Cleanup
)

if ($Help) { Get-Help $PSCommandPath -Detailed; exit 0 }
. "$PSScriptRoot/_common.ps1"

$profiles = @(if ($Budget -eq 'both') { 'full'; 'smoke' } else { $Budget.ToLowerInvariant() })
$modelStages = foreach ($profile in $profiles) { "Train-$profile"; "Evaluate-$profile"; "Verify-$profile" }
$repeatStages = @('Repeat-Evaluation', 'Verify-Repeat')
if ($profiles.Count -gt 1) { $repeatStages += @('Repeat-Evaluation-smoke', 'Verify-Repeat-smoke') }
$protectionStages = @('Research-Training', 'Research-Evaluation', 'Output-Protection',
    'Invalid-Model', 'Invalid-Mode', 'Research-Cold-Start', 'Alternate-Split', 'Wrong-Training-Binding',
    'Alternate-Generate', 'Alternate-Ingest', 'Alternate-Validate', 'Alternate-Features', 'Wrong-Dataset-Split',
    'Evaluate-Subset', 'Verify-Subset', 'Protection-Integrity')

function Invoke-SyntheticData($Destination, $Count, $DataSeed, $Prefix = '') {
    Invoke-Cli "${Prefix}Generate" @('generate', '--children', "$Count", '--seed', "$DataSeed", '--out', "$Destination/generated")
    Invoke-Cli "${Prefix}Ingest" @('ingest', '--source-kind', 'synthetic', '--format', 'root',
        '--input', "$Destination/generated/round1.json", '--manifest', "$Destination/generated/round1.manifest.json", '--out', "$Destination/raw")
    Invoke-Cli "${Prefix}Validate" @('validate', '--input', "$Destination/raw", '--out', "$Destination/clean")
}

function Get-ArtifactSnapshot([string[]]$Folders) {
    foreach ($folder in $Folders) {
        Get-ChildItem -LiteralPath $folder -File -Recurse | Sort-Object FullName |
            Get-FileHash -Algorithm SHA256 | ForEach-Object { "$($_.Hash) $($_.Path)" }
    }
}

function Invoke-ProtectionChecks($Profile) {
    $out = $run.Directory
    $destination = "$out/protection"
    $existing = "$out/evaluation-$Profile"
    $folders = @("$out/generated", "$out/raw", "$out/clean", "$out/features", "$out/folds",
        "$out/models-$Profile", $existing)
    $before = @(Get-ArtifactSnapshot $folders)
    $config = "ml/configs/training_$Profile.json"
    $training = @('train', '--input', "$out/features", '--folds', "$out/folds", '--config', $config)
    $researchOut = "$destination/research-training"
    # Full config is required to reach the data eligibility check even on a smoke-only run.
    $research = @('train', '--input', "$out/features", '--folds', "$out/folds",
        '--config', 'ml/configs/training_full.json', '--purpose', 'research', '--out', $researchOut)
    Invoke-Cli 'Research-Training' $research 'Research requires eligible current real data' $researchOut
    $researchOut = "$destination/research-evaluation"
    $evaluation = @(Get-EvaluationArgs $Profile $researchOut)
    $evaluation[[Array]::IndexOf($evaluation, '--purpose') + 1] = 'research'
    Invoke-Cli 'Research-Evaluation' $evaluation 'Research protocol is pending team decisions' $researchOut
    Invoke-Cli 'Output-Protection' (Get-EvaluationArgs $Profile $existing) 'Output directory already exists'
    $invalidOut = "$destination/invalid-model"
    Invoke-Cli 'Invalid-Model' ($training + @('--purpose', 'engineering', '--models', 'unknown_model', '--out', $invalidOut)) 'Unknown model ID' $invalidOut
    $invalidOut = "$destination/invalid-mode"
    Invoke-Cli 'Invalid-Mode' (Get-EvaluationArgs $Profile $invalidOut 'invalid-mode') 'invalid choice' $invalidOut
    $researchOut = "$destination/research-cold-start"
    $evaluation = @(Get-EvaluationArgs $Profile $researchOut 'cold-start')
    $evaluation[[Array]::IndexOf($evaluation, '--purpose') + 1] = 'research'
    Invoke-Cli 'Research-Cold-Start' $evaluation 'Research protocol is pending team decisions' $researchOut
    Invoke-Cli 'Alternate-Split' @('split', '--input', "$out/features", '--mode', 'smoke', '--out', "$destination/alternate-folds")
    $invalidOut = "$destination/wrong-training-binding"
    $evaluation = @(Get-EvaluationArgs $Profile $invalidOut)
    $evaluation[[Array]::IndexOf($evaluation, '--folds') + 1] = "$destination/alternate-folds"
    Invoke-Cli 'Wrong-Training-Binding' $evaluation 'Training run dataset or split binding mismatch' $invalidOut

    # Build a second valid T4 dataset with a different size. Pair it with the original folds.
    $alt = "$destination/alternate-data"
    Invoke-SyntheticData $alt 2 $Seed 'Alternate-'
    Invoke-Cli 'Alternate-Features' @('features', '--input', "$alt/clean", '--source-kind', 'synthetic', '--out', "$alt/features")
    $invalidOut = "$destination/wrong-dataset-split"
    $evaluation = @(Get-EvaluationArgs $Profile $invalidOut)
    $evaluation[[Array]::IndexOf($evaluation, '--input') + 1] = "$alt/features"
    Invoke-Cli 'Wrong-Dataset-Split' $evaluation 'Fold assignments do not match the T4 dataset identity' $invalidOut

    $subset = "$out/evaluation-subset"
    Invoke-Cli 'Evaluate-Subset' ((Get-EvaluationArgs $Profile $subset) + @('--models', 'per_level_mean'))
    Invoke-Step 'Verify-Subset' {
        Invoke-Logged 'Verify-Subset' python @('ml/scripts/_verify-pipeline.py', 'subset', $out, $Profile, $subset)
        Add-LogSummary 'Verify-Subset'
    }
    Invoke-Step 'Protection-Integrity' {
        if (Compare-Object -ReferenceObject $before -DifferenceObject @(Get-ArtifactSnapshot $folders)) {
            throw 'Existing artifact inventory or content changed during protection checks.'
        }
    }
}

$retention = @{
    Requested = [bool]$Cleanup; Status = 'SKIPPED'; Acceptance = 'FAIL'; Retention = 'complete'
    Reason = $(if (!$Cleanup) { 'not_requested' })
    Allowlist = @('generated', 'raw', 'clean', 'features', 'folds', 'models-full', 'models-smoke',
        'protection', 'evaluation-repeat-full', 'evaluation-repeat-smoke')
    Removed = [Collections.Generic.List[string]]::new()
    SuccessRetention = 'evidence_only'
    SaveEvidence = {
        Assert-PlainPath $run.Directory
        $null = @(Get-SafeRunItems $run.Directory)
        $root = $run.Directory
        $files = [ordered]@{
            'generated/round1.manifest.json' = 'data/generator-manifest.json'
            'raw/ingestion_summary.json' = 'data/ingestion_summary.json'
            'clean/quality_report.json' = 'data/quality_report.json'
            'features/feature_report.json' = 'data/feature_report.json'
            'features/feature_schema.json' = 'data/feature_schema.json'
            'folds/split_report.json' = 'data/split_report.json'
        }
        foreach ($profile in $profiles) {
            foreach ($name in 'manifest.json', 'training_config.json', 'training_report.json') {
                $files["models-$profile/$name"] = "training-$profile/$name"
            }
        }
        $inventory = foreach ($source in $files.Keys) {
            $destination = Join-Path "$root/evidence" $files[$source]
            $null = [IO.Directory]::CreateDirectory((Split-Path -Parent $destination))
            [IO.File]::Copy((Join-Path $root $source), $destination)
            $hash = (Get-FileHash -LiteralPath $destination).Hash
            if ($hash -ne (Get-FileHash -LiteralPath (Join-Path $root $source)).Hash) {
                throw "Evidence copy differs from its source: $source"
            }
            "SHA256 $hash | $source (historical source selected for removal) | evidence/$($files[$source])"
        }
        $inventory | Set-Content -LiteralPath "$root/evidence/provenance.txt" -Encoding UTF8
        $verification = [IO.Directory]::CreateDirectory("$root/evidence/verification").FullName
        $checks = foreach ($stage in @('Verify-Data') + $modelStages + $protectionStages + $repeatStages) {
            if ($run.Stages[$stage]) { "$stage $($run.Stages[$stage])" }
        }
        $checks | Set-Content -LiteralPath "$verification/checks.txt" -Encoding UTF8
    }
}

exit (Invoke-Run 'run-synthetic' 'synthetic' 'engineering' ($Budget.ToLowerInvariant()) $OutputDir (@(
    'Inputs', 'Environment', 'Dependencies', 'Generate', 'Ingest', 'Validate', 'Features', 'Split', 'Verify-Data'
) + $modelStages + $protectionStages + $repeatStages + @('Git-Checks')) {
    if ($SkipProtection) {
        foreach ($stage in $protectionStages) { $run.Stages[$stage] = 'SKIPPED (selected by user)' }
    }
    if ($SkipReproducibility) {
        foreach ($stage in $repeatStages) { $run.Stages[$stage] = 'SKIPPED (selected by user)' }
    }
    if ($SkipGitChecks) { $run.Stages['Git-Checks'] = 'SKIPPED (selected by user)' }
    $run.Summary.Add("Synthetic generation: $Children children, seed $Seed")
    $run.Summary.Add('Formal research evaluation eligible: False (synthetic engineering data; T7 research protocol pending)')
    $requiredProfiles = if ($SkipProtection) { $profiles } else { @('full') + $profiles | Select-Object -Unique }
    Confirm-PipelineFiles $requiredProfiles -Verify
    Confirm-Environment
    $out = $run.Directory
    Invoke-SyntheticData $out $Children $Seed
    $null = Read-Validation
    Invoke-FeatureSplit 'synthetic' 'formal'
    Invoke-Step 'Verify-Data' {
        Invoke-Logged 'Verify-Data' python @('ml/scripts/_verify-pipeline.py', 'dataset', $out, "$Children", "$Seed")
        Add-LogSummary 'Verify-Data'
    }
    foreach ($profile in $profiles) { Invoke-ModelEvaluation $profile -Verify }
    $primary = $profiles[0]
    if (!$SkipProtection) { Invoke-ProtectionChecks $primary }
    if (!$SkipReproducibility) {
        foreach ($profile in $profiles) {
            $suffix = if ($profile -eq $primary) { '' } else { "-$profile" }
            $repeat = "$out/evaluation-repeat-$profile"
            $repeatInputs = @("$out/features", "$out/folds", "$out/models-$profile", "$out/evaluation-$profile")
            $snapshot = @(Get-ArtifactSnapshot $repeatInputs)
            Invoke-Cli "Repeat-Evaluation$suffix" (Get-EvaluationArgs $profile $repeat)
            Invoke-Step "Verify-Repeat$suffix" {
                Invoke-Logged "Verify-Repeat$suffix" python @('ml/scripts/_verify-pipeline.py', 'repeat', "$out/evaluation-$profile", $repeat)
                if (Compare-Object -ReferenceObject $snapshot -DifferenceObject @(Get-ArtifactSnapshot $repeatInputs)) {
                    throw 'Repeat evaluation modified an input or original output artifact.'
                }
                $run.Summary.Add("Reproducibility: $profile evaluation repeated with the original T4/T5/T6 inputs; canonical tables, bootstrap intervals and offline report files are byte-identical.")
            }
        }
    }
    if (!$SkipGitChecks) {
        Invoke-Step 'Git-Checks' {
            Invoke-Logged 'Git-Working-Diff' git @('diff', '--check')
            Invoke-Logged 'Git-Index-Diff' git @('diff', '--cached', '--check')
            $protected = @('--', 'AGENTS.md', 'content/', 'web/', 'models/')
            Invoke-Logged 'Git-Protected-Tracked' git (@('diff', 'HEAD', '--exit-code') + $protected)
            Invoke-Logged 'Git-Protected-Untracked' git (@('ls-files', '--others', '--exclude-standard') + $protected)
            if (Get-Content -LiteralPath "$($run.Logs)/Git-Protected-Untracked.log") {
                throw "Untracked protected files found. Log: $($run.Logs)/Git-Protected-Untracked.log"
            }
            Invoke-Logged 'Git-Status' git @('status', '--short', '--branch')
            Invoke-Logged 'Git-Merge-Path' git @('rev-parse', '--git-path', 'MERGE_HEAD')
            $mergePath = (Get-Content -LiteralPath "$($run.Logs)/Git-Merge-Path.log" -Raw).Trim()
            if (Test-Path -LiteralPath $mergePath) { throw 'An unfinished merge is present.' }
        }
    }
} 'synthetic' "-$($Budget.ToLowerInvariant())-n$Children-seed$Seed" $retention)
