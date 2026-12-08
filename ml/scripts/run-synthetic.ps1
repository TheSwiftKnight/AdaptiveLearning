<#
.SYNOPSIS
Verify T1 through T9 in engineering mode, or verify T9 with accepted Bundles.
.PARAMETER Children
Number of generated children. Defaults to 140. Formal split needs at least five.
.PARAMETER Seed
Generator seed. Defaults to 42. Training seeds come from the approved configs.
.PARAMETER Budget
Full (default), smoke, or both. Both shares the same generated data, features and five folds.
.PARAMETER SkipProtection
Skip the CLI guard checks and legal evaluation subset.
.PARAMETER SkipReproducibility
Skip byte-for-byte repeat evaluation, Engineering Bundle refit and inference vector generation.
.PARAMETER ReuseBundleRun
Verify only T9 in a fresh output directory using trusted, accepted Full or Smoke Bundles and their export receipts.
.PARAMETER SkipGitChecks
Skip read-only verification of protected repository paths.
.PARAMETER OutputDir
New run directory under an existing parent. Defaults to data/report/synthetic/.
.PARAMETER Cleanup
Retain evaluation, Engineering Bundles, main inference vectors and acceptance evidence.
.PARAMETER ExperimentConfig
Optional T10 config. Run one Nested Search for its configured Baseline budget.
.PARAMETER EngineeringApprovalFixture
Exercise the approved v2 delivery path using synthetic-only approval evidence.
.PARAMETER EngineeringModels
Explicit model IDs for the synthetic approval acceptance path.
.EXAMPLE
.\ml\scripts\run-synthetic.ps1 -Budget both
#>
param(
    [int]$Children = 140, [long]$Seed = 42,
    [ValidateSet('full','smoke','both')][string]$Budget = 'full',
    [switch]$SkipProtection, [switch]$SkipReproducibility, [switch]$SkipGitChecks,
    [string]$OutputDir, [switch]$Help, [switch]$Cleanup, [string]$ReuseBundleRun,
    [string]$ExperimentConfig, [switch]$EngineeringApprovalFixture, [string[]]$EngineeringModels
)

if ($Help) { Get-Help $PSCommandPath -Detailed; exit 0 }
. "$PSScriptRoot/_common.ps1"

if ($ReuseBundleRun -and $ExperimentConfig) { throw 'Bundle replay and a new experiment are separate modes.' }
if ($EngineeringApprovalFixture -and (!$ExperimentConfig -or !$EngineeringModels)) {
    throw 'The Engineering Approval Fixture requires -ExperimentConfig and explicit -EngineeringModels.'
}
if ($EngineeringModels -and !$EngineeringApprovalFixture) { throw '-EngineeringModels requires -EngineeringApprovalFixture.' }
if ($ExperimentConfig) {
    $ExperimentConfig = (Resolve-Path -LiteralPath $ExperimentConfig).ProviderPath
    Assert-PlainPath $ExperimentConfig
}

$profiles = @(if ($Budget -eq 'both') { 'full'; 'smoke' } else { $Budget.ToLowerInvariant() })
$modelStages = foreach ($profile in $profiles) { "Train-$profile"; "Evaluate-$profile"; "Verify-$profile" }
$bundleStages = foreach ($profile in $profiles) { "Refit-$profile"; "Validate-Bundle-$profile"; "Reload-Bundle-$profile"; "Verify-Bundle-$profile" }
$bundleRepeatStages = foreach ($profile in $profiles) { "Repeat-Refit-$profile"; "Verify-Bundle-Repeat-$profile" }
$inferenceStages = foreach ($profile in $profiles) { "Inference-Vectors-$profile"; "Verify-Inference-$profile" }
$experimentStages = @(if ($ExperimentConfig) { 'Experiment-Config'; 'Nested-Training'; 'Compare-Experiment'; 'Verify-Experiment' })
$approvalStages = @(if ($EngineeringApprovalFixture) {
    'Final-Tuning'; 'Approval-Request'; 'Engineering-Approval-Fixture'; 'Approval-Request-Rejection';
    'Synthetic-Research-Rejection'; 'Approved-Refit'; 'Approved-Vectors'; 'Verify-Approved-Inference';
    'Repeat-Approved-Vectors'; 'Verify-Repeat-Approved-Vectors'
})
$retainedStages = @(if ($Cleanup) { foreach ($profile in $profiles) { "Verify-Retained-Inference-$profile" } })
if ($Cleanup -and $EngineeringApprovalFixture) { $retainedStages += 'Verify-Retained-Approved-Inference' }
$repeatStages = @('Repeat-Evaluation', 'Verify-Repeat')
if ($profiles.Count -gt 1) { $repeatStages += @('Repeat-Evaluation-smoke', 'Verify-Repeat-smoke') }
$repeatStages += $bundleRepeatStages
$protectionStages = @('Research-Training', 'Research-Evaluation', 'Output-Protection',
    'Invalid-Model', 'Invalid-Mode', 'Research-Cold-Start', 'Alternate-Split', 'Wrong-Training-Binding',
    'Alternate-Generate', 'Alternate-Ingest', 'Alternate-Validate', 'Alternate-Features', 'Wrong-Dataset-Split',
    'Evaluate-Subset', 'Verify-Subset', 'Protection-Integrity', 'Research-Refit', 'Invalid-Refit-Rounds',
    'Invalid-Refit-Config', 'Refit-Output-Protection', 'Untrusted-Bundle', 'Wrong-Bundle-Version',
    'Tampered-Bundle', 'Bundle-Protection-Integrity')

$bundleModels = @('per_level_mean', 'logistic_regression', 'random_forest', 'xgboost_static',
    'xgboost_optimized', 'per_level_irt')

function Get-RefitArgs($Profile, $Destination) {
    # Explicit engineering acceptance settings only.
    @('refit', '--input', "$($run.Directory)/features", '--config', "ml/configs/training_$Profile.json",
        '--purpose', 'engineering', '--out', $Destination, '--xgboost-rounds', 'xgboost_static=2',
        '--xgboost-rounds', 'xgboost_optimized=3', '--models') + $bundleModels
}

function Get-BundleBinding($Destination, $Version) {
    @('--input', $Destination, '--expected-model-version', $Version, '--trusted-local')
}

function Invoke-InferenceAcceptance($Profile) {
    $out = $run.Directory
    $bundle = "$out/engineering-bundle-$Profile"
    $receipt = Read-Artifact "$($run.Logs)/Refit-$Profile.log"
    $argsForVectors = @('ml/scripts/generate-inference-vectors.py', '--bundle', $bundle,
        '--bank', 'content/question_bank.json', '--expected-model-version', $receipt.model_version, '--trusted-local')
    Invoke-Step "Inference-Vectors-$Profile" {
        Invoke-Logged "Inference-Vectors-$Profile" python ($argsForVectors + @('--out', "$out/inference-vectors-$Profile.json"))
        if (!$SkipReproducibility) {
            $repeat = [IO.Directory]::CreateDirectory("$out/inference-repeat-$Profile").FullName
            Invoke-Logged "Repeat-Inference-Vectors-$Profile" python ($argsForVectors + @('--out', "$repeat/vectors.json"))
        }
    }
    Invoke-Step "Verify-Inference-$Profile" {
        $verify = @('ml/scripts/_verify-pipeline.py', 'inference', $out, $Profile)
        if (!$SkipReproducibility) { $verify += '--repeat' }
        if (!$SkipProtection) { $verify += '--guards' }
        Invoke-Logged "Verify-Inference-$Profile" python $verify
        Add-LogSummary "Verify-Inference-$Profile"
    }
}

function Save-InferenceEvidence {
    $directory = [IO.Directory]::CreateDirectory("$($run.Directory)/evidence").FullName
    $lines = foreach ($profile in $profiles) {
        foreach ($name in "engineering-bundle-$profile/manifest.json", "inference-vectors-$profile.json") {
            $hash = (Get-FileHash -LiteralPath (Join-Path $run.Directory $name)).Hash.ToLowerInvariant()
            "SHA256 $hash | $name"
        }
        "Verify-Inference-$profile $($run.Stages["Verify-Inference-$profile"])"
    }
    $lines | Set-Content -LiteralPath "$directory/inference.txt" -Encoding UTF8
}

function Test-RetainedInference {
    foreach ($profile in $profiles) {
        Invoke-Step "Verify-Retained-Inference-$profile" {
            Invoke-Logged "Verify-Retained-Inference-$profile" python @(
                'ml/scripts/_verify-pipeline.py', 'inference', $run.Directory, $profile, '--retained')
            Add-LogSummary "Verify-Retained-Inference-$profile"
        }
    }
    if ($EngineeringApprovalFixture) { Invoke-ApprovedVerification 'Verify-Retained-Approved-Inference' -Retained }
}

function Invoke-ApprovedVerification($Stage, [switch]$Retained) {
    $experiment = "$($run.Directory)/experiment"
    $verify = @('ml/scripts/_verify-pipeline.py', 'approved-inference', "$experiment/v2-bundle",
        "$experiment/v2-vectors.json", "$($run.Logs)/Approved-Refit.log")
    if ($Retained) { $verify += '--retained' }
    Invoke-Step $Stage { Invoke-Logged $Stage python $verify; Add-LogSummary $Stage }
}

function Invoke-SyntheticExperiment($Profile) {
    $out = $run.Directory
    $experiment = "$out/experiment"
    Invoke-T10Experiment $ExperimentConfig $out "$out/models-$Profile" $experiment
    Invoke-Step 'Verify-Experiment' {
        Invoke-Logged 'Verify-Experiment' python @('ml/scripts/_verify-pipeline.py', 'experiment', $experiment,
            "$($run.Logs)/Experiment-Config.log")
        Add-LogSummary 'Verify-Experiment'
    }
    if (!$EngineeringApprovalFixture) { return }

    $comparison = Read-Artifact "$($run.Logs)/Compare-Experiment.log"
    Invoke-T10Final $ExperimentConfig "$out/features" "$experiment/comparison" $comparison.comparison_fingerprint `
        $experiment $EngineeringModels
    $approval = "$experiment/engineering-approval-fixture.json"
    $request = "$experiment/approval-request.json"
    Invoke-Step 'Engineering-Approval-Fixture' {
        Invoke-Logged 'Engineering-Approval-Fixture' python @('ml/scripts/_verify-pipeline.py', 'approval-fixture',
            "$out/features", "$experiment/final", $request, $approval)
    }
    $receipt = Read-Artifact "$($run.Logs)/Engineering-Approval-Fixture.log"
    $pin = $receipt.approval_fingerprint
    if ($SkipProtection) {
        $run.Stages['Approval-Request-Rejection'] = 'SKIPPED (selected by user)'
        $run.Stages['Synthetic-Research-Rejection'] = 'SKIPPED (selected by user)'
    } else {
        $invalid = "$experiment/unapproved-bundle"
        Invoke-Cli 'Approval-Request-Rejection' (Get-T10RefitArgs $ExperimentConfig "$out/features" `
            "$experiment/comparison" "$experiment/final" $request $pin $invalid 'engineering') 'explicit' $invalid
        $invalid = "$experiment/research-bundle"
        Invoke-Cli 'Synthetic-Research-Rejection' (Get-T10RefitArgs $ExperimentConfig "$out/features" `
            "$experiment/comparison" "$experiment/final" $approval $pin $invalid 'research') 'eligible current real' $invalid
    }
    $bundle = "$experiment/v2-bundle"
    Invoke-Cli 'Approved-Refit' (Get-T10RefitArgs $ExperimentConfig "$out/features" "$experiment/comparison" `
        "$experiment/final" $approval $pin $bundle 'engineering')
    $version = (Read-Artifact "$($run.Logs)/Approved-Refit.log").model_version
    Invoke-T10Vectors $bundle "$experiment/v2-vectors.json" $version
    Invoke-ApprovedVerification 'Verify-Approved-Inference'
    if ($SkipReproducibility) {
        $run.Stages['Repeat-Approved-Vectors'] = 'SKIPPED (selected by user)'
        $run.Stages['Verify-Repeat-Approved-Vectors'] = 'SKIPPED (selected by user)'
    } else {
        $repeat = "$experiment/v2-vectors-repeat.json"
        Invoke-T10Vectors $bundle $repeat $version 'Repeat-Approved-Vectors'
        Invoke-Step 'Verify-Repeat-Approved-Vectors' {
            if ((Get-FileHash -LiteralPath "$experiment/v2-vectors.json").Hash -ne (Get-FileHash -LiteralPath $repeat).Hash) {
                throw 'Approved v2 inference vectors changed on replay.'
            }
        }
    }
}

function Invoke-BundleAcceptance($Profile) {
    $out = $run.Directory
    $destination = "$out/engineering-bundle-$Profile"
    $before = @(Get-ArtifactSnapshot @("$out/features"))
    Invoke-Cli "Refit-$Profile" (Get-RefitArgs $Profile $destination)
    $receipt = Read-Artifact "$($run.Logs)/Refit-$Profile.log"
    $binding = Get-BundleBinding $destination $receipt.model_version
    Invoke-Cli "Validate-Bundle-$Profile" (@('validate-bundle') + $binding)
    Invoke-Cli "Reload-Bundle-$Profile" (@('reload-bundle') + $binding)
    Invoke-Step "Verify-Bundle-$Profile" {
        Invoke-Logged "Verify-Bundle-$Profile" python @('ml/scripts/_verify-pipeline.py', 'bundle', $out, $Profile)
        if (Compare-Object -ReferenceObject $before -DifferenceObject @(Get-ArtifactSnapshot @("$out/features"))) {
            throw 'Refit modified the T4 input.'
        }
        $run.Summary.Add("Engineering Bundle ${Profile}: $destination | $($receipt.model_version) | six models, Prediction Parity passed")
    }
    if (!$SkipReproducibility) {
        $repeat = "$out/engineering-bundle-repeat-$Profile"
        $folders = @("$out/features", $destination)
        $before = @(Get-ArtifactSnapshot $folders)
        Invoke-Cli "Repeat-Refit-$Profile" (Get-RefitArgs $Profile $repeat)
        Invoke-Step "Verify-Bundle-Repeat-$Profile" {
            Invoke-Logged "Verify-Bundle-Repeat-$Profile" python @('ml/scripts/_verify-pipeline.py', 'bundle-repeat', $destination, $repeat)
            if (Compare-Object -ReferenceObject $before -DifferenceObject @(Get-ArtifactSnapshot $folders)) {
                throw 'Repeat refit modified the T4 input or primary Bundle.'
            }
            Add-LogSummary "Verify-Bundle-Repeat-$Profile"
        }
    }
}

function Invoke-BundleProtection($Profile) {
    $out = $run.Directory
    $bundle = "$out/engineering-bundle-$Profile"
    $protection = [IO.Directory]::CreateDirectory("$out/protection").FullName
    $folders = @("$out/features", $bundle)
    $before = @(Get-ArtifactSnapshot $folders)
    $receipt = Read-Artifact "$($run.Logs)/Refit-$Profile.log"
    $invalidOut = "$protection/research-refit"
    $research = @(Get-RefitArgs $Profile $invalidOut)
    $research[[Array]::IndexOf($research, '--purpose') + 1] = 'research'
    Invoke-Cli 'Research-Refit' $research 'Research refit requires refit-approved' $invalidOut
    $invalidOut = "$protection/invalid-refit-rounds"
    $invalid = @(Get-RefitArgs $Profile $invalidOut)
    $invalid[[Array]::IndexOf($invalid, 'xgboost_static=2')] = 'xgboost_static=0'
    Invoke-Cli 'Invalid-Refit-Rounds' $invalid 'boosting rounds' $invalidOut
    $invalidConfig = "$protection/invalid-refit-config.json"
    $invalidOut = "$protection/invalid-refit-config-bundle"
    [IO.File]::WriteAllText($invalidConfig, '{"schema_version":"invalid"}')
    $invalid = @(Get-RefitArgs $Profile $invalidOut)
    $invalid[[Array]::IndexOf($invalid, '--config') + 1] = $invalidConfig
    Invoke-Cli 'Invalid-Refit-Config' $invalid 'Training configuration has unknown or missing keys' $invalidOut
    Invoke-Cli 'Refit-Output-Protection' (Get-RefitArgs $Profile $bundle) 'Bundle output already exists'
    Invoke-Cli 'Untrusted-Bundle' @('reload-bundle', '--input', $bundle, '--expected-model-version', $receipt.model_version) 'trusted_local'
    Invoke-Cli 'Wrong-Bundle-Version' (@('reload-bundle') + (Get-BundleBinding $bundle ('t8-eng-' + ('0' * 64)))) 'model_version'
    $tampered = "$protection/tampered-bundle"
    Invoke-Step 'Tampered-Bundle' {
        Copy-Item -LiteralPath $bundle -Destination $tampered -Recurse
        [IO.File]::AppendAllText("$tampered/training_summary.json", ' ')
        Invoke-Logged 'Tampered-Bundle' python (@('-m', 'adaptive_ml.cli', 'reload-bundle') +
            (Get-BundleBinding $tampered $receipt.model_version)) 'SHA-256'
    }
    Invoke-Step 'Bundle-Protection-Integrity' {
        if (Compare-Object -ReferenceObject $before -DifferenceObject @(Get-ArtifactSnapshot $folders)) {
            throw 'Bundle protection checks modified the T4 input or primary Bundle.'
        }
    }
}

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
    Invoke-Cli 'Research-Evaluation' $evaluation 'Research evaluation requires' $researchOut
    Invoke-Cli 'Output-Protection' (Get-EvaluationArgs $Profile $existing) 'Output directory already exists'
    $invalidOut = "$destination/invalid-model"
    Invoke-Cli 'Invalid-Model' ($training + @('--purpose', 'engineering', '--models', 'unknown_model', '--out', $invalidOut)) 'Unknown model ID' $invalidOut
    $invalidOut = "$destination/invalid-mode"
    Invoke-Cli 'Invalid-Mode' (Get-EvaluationArgs $Profile $invalidOut 'invalid-mode') 'invalid choice' $invalidOut
    $researchOut = "$destination/research-cold-start"
    $evaluation = @(Get-EvaluationArgs $Profile $researchOut 'cold-start')
    $evaluation[[Array]::IndexOf($evaluation, '--purpose') + 1] = 'research'
    Invoke-Cli 'Research-Cold-Start' $evaluation 'Research evaluation requires' $researchOut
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
        'protection', 'evaluation-repeat-full', 'evaluation-repeat-smoke',
        'engineering-bundle-repeat-full', 'engineering-bundle-repeat-smoke',
        'inference-repeat-full', 'inference-repeat-smoke')
    Removed = [Collections.Generic.List[string]]::new()
    SuccessRetention = 'evidence_and_engineering_bundles'
    VerifyRetained = { Test-RetainedInference }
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
        $checks = foreach ($stage in @('Verify-Data') + $modelStages + $bundleStages + $inferenceStages + $protectionStages + $repeatStages + $experimentStages + $approvalStages) {
            if ($run.Stages[$stage]) { "$stage $($run.Stages[$stage])" }
        }
        $checks | Set-Content -LiteralPath "$verification/checks.txt" -Encoding UTF8
        Save-InferenceEvidence
    }
}

if ($ReuseBundleRun) {
    $sourceRun = (Resolve-Path -LiteralPath $ReuseBundleRun).Path
    Assert-PlainPath $sourceRun
    $retention.Allowlist = @('inference-repeat-full', 'inference-repeat-smoke')
    $retention.SaveEvidence = { Save-InferenceEvidence }
    $copyStages = foreach ($profile in $profiles) { "Reuse-Bundle-$profile" }
    exit (Invoke-Run 'run-synthetic (inference reuse)' 'synthetic' 'engineering' ($Budget.ToLowerInvariant()) $OutputDir (
        @($copyStages) + @($inferenceStages) + $retainedStages
    ) {
        foreach ($profile in $profiles) {
            Invoke-Step "Reuse-Bundle-$profile" {
                $sourceBundle = "$sourceRun/engineering-bundle-$profile"
                $receiptPath = "$sourceRun/logs/Refit-$profile.log"
                Assert-PlainPath $receiptPath
                $receipt = Read-Artifact $receiptPath
                Invoke-Logged "Reuse-Bundle-$profile" python (@('-m', 'adaptive_ml.cli', 'validate-bundle') +
                    (Get-BundleBinding $sourceBundle $receipt.model_version))
                Copy-Item -LiteralPath $sourceBundle -Destination "$($run.Directory)/engineering-bundle-$profile" -Recurse
                [IO.File]::Copy($receiptPath, "$($run.Logs)/Refit-$profile.log")
            }
            Invoke-InferenceAcceptance $profile
        }
    } 'synthetic' "-inference-$($Budget.ToLowerInvariant())" $retention @($sourceRun))
}

exit (Invoke-Run 'run-synthetic' 'synthetic' 'engineering' ($Budget.ToLowerInvariant()) $OutputDir (@(
    'Inputs', 'Environment', 'Dependencies', 'Generate', 'Ingest', 'Validate', 'Features', 'Split', 'Verify-Data'
) + $modelStages + $bundleStages + $inferenceStages + $protectionStages + $repeatStages + $experimentStages + $approvalStages + @('Git-Checks') + $retainedStages) {
    if ($SkipProtection) {
        foreach ($stage in $protectionStages) { $run.Stages[$stage] = 'SKIPPED (selected by user)' }
    }
    if ($SkipReproducibility) {
        foreach ($stage in $repeatStages) { $run.Stages[$stage] = 'SKIPPED (selected by user)' }
    }
    if ($SkipGitChecks) { $run.Stages['Git-Checks'] = 'SKIPPED (selected by user)' }
    $run.Summary.Add("Synthetic generation: $Children children, seed $Seed")
    $run.Summary.Add('Formal research evaluation eligible: False (synthetic engineering data)')
    $requiredProfiles = if ($SkipProtection) { $profiles } else { @('full') + $profiles | Select-Object -Unique }
    Confirm-PipelineFiles $requiredProfiles -Verify
    Confirm-Environment
    if ($ExperimentConfig) {
        $receipt = Read-T10Config $ExperimentConfig
        if ($receipt.resolved_config.purpose -cne 'engineering') {
            throw 'Synthetic data requires an engineering Experiment Config.'
        }
        $experimentBudget = $receipt.resolved_config.baseline.training.budget
        if ($experimentBudget -notin $profiles -or $receipt.resolved_config.tuning.split.outer_folds -ne 5) {
            throw 'Synthetic T10 requires five outer folds and a Baseline budget selected by -Budget.'
        }
    }
    $out = $run.Directory
    Invoke-SyntheticData $out $Children $Seed
    $null = Read-Validation
    Invoke-FeatureSplit 'synthetic' 'formal'
    Invoke-Step 'Verify-Data' {
        Invoke-Logged 'Verify-Data' python @('ml/scripts/_verify-pipeline.py', 'dataset', $out, "$Children", "$Seed")
        Add-LogSummary 'Verify-Data'
    }
    foreach ($profile in $profiles) { Invoke-ModelEvaluation $profile -Verify }
    foreach ($profile in $profiles) { Invoke-BundleAcceptance $profile }
    foreach ($profile in $profiles) { Invoke-InferenceAcceptance $profile }
    if ($ExperimentConfig) { Invoke-SyntheticExperiment $experimentBudget }
    $primary = $profiles[0]
    if (!$SkipProtection) {
        Invoke-ProtectionChecks $primary
        Invoke-BundleProtection $primary
    }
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
} 'synthetic' "-$($Budget.ToLowerInvariant())-n$Children-seed$Seed" $retention @($ExperimentConfig))
