$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).Path

$reportRoot = Join-Path $repo 'data/report'

function Assert-PlainPath($Path) {
    for ($current = $Path; $current; $current = Split-Path -Parent $current) {
        $item = Get-Item -LiteralPath $current -Force -ErrorAction Stop
        if ($item.PSProvider.Name -ne 'FileSystem') { throw "Path is outside the FileSystem provider: $current" }
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Path fails reparse-point rule: $current" }
    }
}

function Test-Within($Path, $Root) {
    $prefix = $Root.TrimEnd('\', '/') + [IO.Path]::DirectorySeparatorChar
    return $Path.Equals($Root, [StringComparison]::OrdinalIgnoreCase) -or
        $Path.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)
}

function New-RunDirectory($Category, $Tag, $Destination, [string[]]$Inputs) {
    if ($Destination) {
        $path = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Destination)
        $parent = Split-Path -Parent $path
        Assert-PlainPath $parent
        if (Get-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue) {
            throw 'Output directory already exists. Choose a new path.'
        }
        foreach ($inputPath in $Inputs) {
            if (!$inputPath) { continue }
            $inputFull = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($inputPath)
            if ((Test-Within $inputFull $path) -or (Test-Within $path $inputFull)) {
                throw 'Output directory overlaps an input path.'
            }
        }
    } else {
        $parent = Join-Path $reportRoot $Category
        foreach ($folder in (Join-Path $repo 'data'), $reportRoot, $parent) {
            Assert-PlainPath (Split-Path -Parent $folder)
            if (!(Get-Item -LiteralPath $folder -Force -ErrorAction SilentlyContinue)) {
                $null = [IO.Directory]::CreateDirectory($folder)
            }
            Assert-PlainPath $folder
        }
        $timestamp = Get-Date -Format 'yyyyMMdd-HHmmss'
        $path = Join-Path $parent "$timestamp$Tag"
    }

    # Move within the same parent to publish atomically without replacing a concurrent run.
    $staging = Join-Path $parent ".creating-$([guid]::NewGuid().ToString('N'))"
    $null = [IO.Directory]::CreateDirectory($staging)
    try {
        while ($true) {
            try {
                [IO.Directory]::Move($staging, $path)
                return $path
            } catch {
                if ($Destination -or !(Get-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue)) { throw }
                $path = Join-Path $parent "$timestamp$Tag-$([guid]::NewGuid().ToString('N').Substring(0,8))"
            }
        }
    } finally {
        if ([IO.Directory]::Exists($staging)) { [IO.Directory]::Delete($staging) }
    }
}

function Test-PytestAlias($Item, $PytestTemp) {
    if (!$PytestTemp -or (Split-Path -Parent $Item.FullName) -ne $PytestTemp) { return $false }
    if ($Item.LinkType -ne 'SymbolicLink' -or !$Item.PSIsContainer -or $Item.Name -cnotmatch '^(.+)current$') {
        return $false
    }
    $targetPattern = '^' + [regex]::Escape($Matches[1]) + '[0-9]+$'
    $target = @($Item.Target)
    if ($target.Count -ne 1 -or ![IO.Path]::IsPathRooted($target[0])) { return $false }
    $resolved = [IO.Path]::GetFullPath($target[0])
    if ((Split-Path -Parent $resolved) -ne $PytestTemp -or
        (Split-Path -Leaf $resolved) -cnotmatch $targetPattern) { return $false }
    Assert-PlainPath $resolved
    return [IO.Directory]::Exists($resolved)
}

function Get-SafeRunItems($Directory, $PytestTemp) {
    foreach ($item in (Get-ChildItem -LiteralPath $Directory -Force)) {
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            if (!(Test-PytestAlias $item $PytestTemp)) {
                throw "Cleanup blocked by reparse-point rule: $($item.FullName)"
            }
            $item
            continue
        }
        $item
        if ($item.PSIsContainer) { Get-SafeRunItems $item.FullName $PytestTemp }
    }
}

function Get-RunSize($Directory, $PytestTemp) {
    [long]((Get-SafeRunItems $Directory $PytestTemp | Where-Object { !$_.PSIsContainer } |
        Measure-Object -Property Length -Sum).Sum)
}

function Test-RetainedOutputName($Name) {
    return $Name -in @('report.txt', 'logs', 'junit.xml', 'evidence', 'evaluation-full',
        'evaluation-smoke', 'evaluation-subset', 'engineering-bundle-full', 'engineering-bundle-smoke',
        'inference-vectors-full.json', 'inference-vectors-smoke.json', 'experiment')
}

function Get-CleanupTargetItems($Path, $PytestTemp) {
    $items = @(Get-SafeRunItems $Path $PytestTemp)
    # Automatic publishes evidence alongside pytest-temp. Everything inside it
    # belongs to pytest, including mock acceptance runs.
    if ($Path -ne $PytestTemp) {
        $retained = @($items | Where-Object { Test-RetainedOutputName $_.Name })
        if ($retained.Count) {
            throw "Cleanup blocked by retained-output rule: $($retained.FullName -join '; ')"
        }
    }
    $items
}

function Invoke-RunCleanup($RunDirectory, [string[]]$Targets, [string[]]$Allowlist, $Cleanup) {
    if (!$run.Directory -or $RunDirectory -ne $run.Directory) { throw 'Cleanup requires the current run directory.' }
    Assert-PlainPath $RunDirectory
    foreach ($relative in '.git', '.agents', '.codex', '.aws', 'content', 'web', 'models', 'ml', 'docs',
        'data/raw', 'data/processed', 'data/synthetic') {
        if (Test-Within $RunDirectory ([IO.Path]::GetFullPath((Join-Path $repo $relative)))) {
            throw 'Cleanup inside a protected repository directory is prohibited.'
        }
    }

    if ($run.Category -notin @('automatic', 'synthetic')) {
        throw "Cleanup blocked by run-category rule: $RunDirectory ($($run.Category))"
    }
    $pytestTemp = if ($run.Category -eq 'automatic') { Join-Path $RunDirectory 'pytest-temp' }
    $paths = foreach ($target in $Targets) {
        if ($target -cnotmatch '\A[a-z][a-z0-9-]+\z' -or $target -cnotin $Allowlist) {
            throw "Cleanup target is outside the allowlist: $target"
        }
        $path = Join-Path $RunDirectory $target
        if (Test-RetainedOutputName $target) { throw "Cleanup blocked by retained-output rule: $path" }
        if ($pytestTemp -and $path -ne $pytestTemp) { throw "Cleanup blocked by pytest-temp boundary rule: $path" }
        if ($path -eq $RunDirectory -or !(Test-Within $path $RunDirectory)) { throw 'Cleanup target escapes the run.' }
        if (!(Get-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue)) { continue }
        Assert-PlainPath $path
        if (!(Test-Path -LiteralPath $path -PathType Container)) { throw "Cleanup target is not a directory: $path" }
        $null = @(Get-CleanupTargetItems $path $pytestTemp)
        $path
    }
    $Cleanup.Before = Get-RunSize $RunDirectory $pytestTemp
    $failure = $null
    try {
        foreach ($path in $paths) {
            Assert-PlainPath $path
            $items = @(Get-CleanupTargetItems $path $pytestTemp)
            $Cleanup.Attempted = $true
            foreach ($alias in $items | Where-Object { $_.Attributes -band [IO.FileAttributes]::ReparsePoint }) {
                $currentAlias = Get-Item -LiteralPath $alias.FullName -Force
                if (!(Test-PytestAlias $currentAlias $pytestTemp)) {
                    throw "Cleanup blocked by pytest-alias rule after recheck: $($alias.FullName)"
                }
                # Delete the link itself without recursively opening its destination.
                [IO.Directory]::Delete($alias.FullName, $false)
            }
            Remove-Item -LiteralPath $path -Recurse -Force -ErrorAction Stop
            if (Get-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue) { throw "Cleanup target remains: $path" }
            $Cleanup.Removed.Add((Split-Path -Leaf $path))
        }
    } catch {
        $failure = $_
        throw
    } finally {
        try { $Cleanup.After = Get-RunSize $RunDirectory $pytestTemp }
        catch { if (!$failure) { throw } }
    }
}

function Get-CleanupSummary($Cleanup, $Directory) {
    ''
    'CLEANUP'
    "Requested: $($Cleanup.Requested)"
    "Status: $($Cleanup.Status)"
    "artifact_retention=$($Cleanup.Retention)"
    if ($Cleanup.Reason) { "Reason: $($Cleanup.Reason)" }
    if ($null -ne $Cleanup.Before) { 'Size before cleanup: {0:F4} MiB' -f ($Cleanup.Before / 1MB) }
    if ($null -ne $Cleanup.After) {
        'Size after cleanup: {0:F4} MiB' -f ($Cleanup.After / 1MB)
        'Space reclaimed: {0:F4} MiB' -f (($Cleanup.Before - $Cleanup.After) / 1MB)
    }
    if ($Cleanup.Removed.Count) { "Removed: $($Cleanup.Removed -join ', ')" }
    if ($Directory) {
        $retained = @('report.txt') + @(Get-ChildItem -LiteralPath $Directory -Force -Name |
            Where-Object { $_ -ne 'report.txt' })
        "Retained: $($retained -join ', ')"
    }
}

function Invoke-Run($Name, $Source, $Purpose, $Profile, $Destination, [string[]]$Stages, [scriptblock]$Body, $Category, $Tag, $Cleanup, [string[]]$Inputs) {
    $run = @{
        Directory = $null; Stages = [ordered]@{}; Summary = [Collections.Generic.List[string]]::new()
        Private = $Source -eq 'real'; Overall = 'FAIL'; Started = [DateTimeOffset]::Now
        Activity = $Name; Category = $Category
        Interactive = $Host.Name -eq 'ConsoleHost' -and ![Console]::IsOutputRedirected -and
            $ProgressPreference -notin @('SilentlyContinue', 'Ignore')
    }
    $run.Stages['Output'] = 'BLOCKED'
    foreach ($stage in $Stages) { $run.Stages[$stage] = 'BLOCKED' }
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $locationPushed = $false
    try {
        $run.Stages['Output'] = 'FAIL'
        $run.Directory = New-RunDirectory $Category $Tag $Destination $Inputs
        $run.Logs = [IO.Directory]::CreateDirectory((Join-Path $run.Directory 'logs')).FullName
        $run.Stages['Output'] = "PASS ($($clock.Elapsed.TotalSeconds.ToString('F2')) s)"
        Push-Location -LiteralPath $repo
        $locationPushed = $true
        & $Body
        $run.Overall = 'PASS'
        if (!$Cleanup) { $run.Summary.Add('artifact_retention=complete') }
        if ($Cleanup) {
            $Cleanup.Acceptance = 'PASS'
            if ($Cleanup.Requested) {
                $Cleanup.Status = 'FAIL'
                if ($Cleanup.SaveEvidence) { & $Cleanup.SaveEvidence }
                @(
                    'Pipeline acceptance: PASS'
                    'Cleanup pending'
                    foreach ($stage in $run.Stages.Keys) { "$stage  $($run.Stages[$stage])" }
                    $run.Summary
                ) | Set-Content -LiteralPath (Join-Path $run.Directory 'report.txt') -Encoding UTF8
                Invoke-RunCleanup $run.Directory $Cleanup.Allowlist $Cleanup.Allowlist $Cleanup
                if ($Cleanup.VerifyRetained) { & $Cleanup.VerifyRetained }
                $Cleanup.Status = 'PASS'
                $Cleanup.Retention = $Cleanup.SuccessRetention
                if ($Category -eq 'synthetic') {
                    $run.Summary.Add('Primary Engineering Bundles and inference vectors remain available. Fold models require rebuilding.')
                }
            }
        }
    } catch {
        if ($run.Overall -ne 'BLOCKED') { $run.Overall = 'FAIL' }
        if ($Cleanup -and $Cleanup.Status -eq 'FAIL' -and $Cleanup.Attempted) {
            $Cleanup.Retention = 'partial'
        }
        $run.Summary.Add("Stopped: $($_.Exception.Message)")
    } finally {
        if ($locationPushed) { Pop-Location }
        if ($run.Directory) {
            $artifacts = @(Get-ChildItem -LiteralPath $run.Directory -Directory -Name -ErrorAction SilentlyContinue |
                Where-Object { $_ -ne 'logs' })
            if ($artifacts.Count) { $run.Summary.Add("Artifact directories: $($artifacts -join ', ')") }
        }
        if ($Cleanup -and $Cleanup.Acceptance -ne 'PASS') { $Cleanup.Reason = 'pipeline_failed' }
        $lines = @(
            'ML PIPELINE EXECUTION REPORT'
            "Script: $Name | Source: $Source | Purpose: $Purpose | Profile: $Profile"
            "Started: $($run.Started.ToString('o')) | Duration: $($clock.Elapsed.TotalSeconds.ToString('F2')) s"
            "Overall Status: $($run.Overall)"
            ''
            'STAGES AND CHECKS'
            foreach ($stage in $run.Stages.Keys) { "$stage  $($run.Stages[$stage])" }
            ''
            if ($Cleanup) { "Pipeline acceptance: $($Cleanup.Acceptance)" }
            $run.Summary
            if ($run.Directory) {
                "Run directory: $($run.Directory)"
                "Logs: $($run.Logs)"
                "Report: $(Join-Path $run.Directory 'report.txt')"
            }
            if ($Cleanup) { Get-CleanupSummary $Cleanup $run.Directory }
        )
        if ($run.Directory) {
            try { $lines | Set-Content -LiteralPath (Join-Path $run.Directory 'report.txt') -Encoding UTF8 }
            catch {
                $run.Overall = 'FAIL'
                $lines[3] = 'Overall Status: FAIL'
                $lines += "Could not save report: $($_.Exception.Message)"
            }
        }
        $lines | ForEach-Object { Write-Host $_ }
    }
    if ($run.Overall -eq 'PASS') { return 0 }
    return 1
}

function Show-AcceptanceProgress($Stage, $Timer, $ProgressFile, [switch]$Completed, [switch]$Text) {
    if ($Completed) {
        if ($run.Interactive) { Write-Progress -Id 1 -Activity $run.Activity -Completed }
        return
    }
    $finished = 0
    $skipped = 0
    foreach ($name in $run.Stages.Keys) {
        if ($name -eq $Stage) { continue }
        if ($run.Stages[$name] -match '^(PASS|FAIL|EXPECTED_REJECTION)\b') { $finished++ }
        elseif ($run.Stages[$name] -match '^SKIPPED\b') { $skipped++ }
    }
    $elapsed = $Timer.Elapsed.ToString('hh\:mm\:ss')
    $status = "$Stage | $finished/$($run.Stages.Count) stages completed, $skipped skipped | elapsed $elapsed"
    $percent = -1
    if ($ProgressFile) {
        # The launcher writes complete records to a sidecar, independent of pytest output.
        $latest = Get-Content -LiteralPath $ProgressFile -Tail 1 -ErrorAction SilentlyContinue
        if ($latest -match '^(\d+) (\d+) (\d+) (\d+) (\d+)$') {
            $done, $total, $passed, $failed, $errors = $Matches[1..5]
            $status += " | $done/$total tests completed, $passed passed, $failed failed, $errors errors"
            if ([int]$total -gt 0) {
                $percent = [int][Math]::Floor(100 * [int]$done / [int]$total)
                $status += " ($percent%)"
            }
        }
        elseif ($latest -match '^fits (\d+) (\d+)$') {
            $done, $total = $Matches[1..2]
            $status += " | $done/$total fits completed"
            if ([int]$total -gt 0) { $percent = [int][Math]::Floor(100 * [int]$done / [int]$total) }
        }
    }
    if ($run.Interactive) {
        Write-Progress -Id 1 -Activity $run.Activity -Status $status -PercentComplete $percent
    } elseif ($Text) {
        Write-Host $status
    }
}

function Invoke-Step($Stage, [scriptblock]$Operation) {
    $currentStage = $Stage
    $stepTimer = [Diagnostics.Stopwatch]::StartNew()
    $run.Stages[$Stage] = 'FAIL'
    Show-AcceptanceProgress $Stage $stepTimer -Text
    try {
        $status = & $Operation
        $run.Stages[$Stage] = if ($status -eq 'EXPECTED_REJECTION') { $status } else { 'PASS' }
    } finally {
        $run.Stages[$Stage] += " ($($stepTimer.Elapsed.TotalSeconds.ToString('F2')) s)"
        Show-AcceptanceProgress $Stage $stepTimer -Completed
    }
}

function Invoke-Logged($Stage, $Command, [string[]]$Arguments, $ExpectedError, $FailureOutput, $InputText, $ProgressFile) {
    $log = Join-Path $run.Logs "$Stage.log"
    $executable = Get-Command $Command -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (!$executable) { throw "$Stage requires $Command on PATH." }
    $worker = [PowerShell]::Create()
    $progressStage = if ($currentStage) { $currentStage } else { $Stage }
    $timer = if ($stepTimer) { $stepTimer } else { [Diagnostics.Stopwatch]::StartNew() }
    $nextText = $timer.Elapsed.TotalSeconds + 10
    try {
        # Keep the native PowerShell pipeline running while the caller renders progress.
        $null = $worker.AddScript({
            param($Executable, [string[]]$NativeArgs, $LogPath, $Stdin, $WorkingDirectory)
            $ErrorActionPreference = 'Stop'
            Set-Location -LiteralPath $WorkingDirectory
            [IO.File]::WriteAllText($LogPath, '')
            $ErrorActionPreference = 'Continue'
            $PSNativeCommandUseErrorActionPreference = $false
            & {
                if ($Stdin) { $Stdin | & $Executable @NativeArgs 2>&1 }
                else { & $Executable @NativeArgs 2>&1 }
            } | ForEach-Object { "$_" } |
                Add-Content -LiteralPath $LogPath -Encoding UTF8 -ErrorAction Stop
            $LASTEXITCODE
        }.ToString()).AddArgument($executable.Source).AddArgument($Arguments).
            AddArgument($log).AddArgument($InputText).AddArgument((Get-Location).ProviderPath)
        $pending = $worker.BeginInvoke()
        while (!$pending.AsyncWaitHandle.WaitOne(1000)) {
            $textDue = $timer.Elapsed.TotalSeconds -ge $nextText
            Show-AcceptanceProgress $progressStage $timer $ProgressFile -Text:$textDue
            if ($textDue) { $nextText += 10 }
        }
        $codes = $worker.EndInvoke($pending)
        $code = if ($codes.Count -eq 1) { [int]$codes[0] }
        if ($ProgressFile) { Show-AcceptanceProgress $progressStage $timer $ProgressFile -Text }
    } finally {
        $worker.Dispose()
    }
    $raw = [string](Get-Content -LiteralPath $log -Raw)
    if ($ExpectedError) {
        if ($code -ne 2 -or $raw -notmatch $ExpectedError) {
            throw "$Stage ($Command) expected CLI exit 2 matching '$ExpectedError'; got $code. Log: $log"
        }
        if ($FailureOutput -and (Test-Path -LiteralPath $FailureOutput)) {
            throw "$Stage published an output directory after rejection. Log: $log"
        }
        $run.Summary.Add("$Stage rejected with exit 2 ($ExpectedError). Log: $log")
        return 'EXPECTED_REJECTION'
    }
    if ($code -ne 0 -or $null -eq $code) {
        $errorLines = @($raw.Trim() -split '\r?\n')
        $detail = $errorLines[-1]
        if ($run.Private) {
            # Match fixed messages only. Record-specific detail stays in the local log.
            $detail = switch -Regex ($raw) {
                'No eligible Round 1 sessions' { 'No eligible Round 1 sessions.'; break }
                'at least five|requires 5|requires at least' { 'Insufficient data for the selected split or model.'; break }
                'bank fingerprint|plans fingerprint|Stale real artifact' { 'Current bank or plans binding failed.'; break }
                default { 'See local log for command diagnostics.' }
            }
        }
        $operation = if ($Arguments.Count -gt 2 -and $Arguments[0] -eq '-m' -and
            $Arguments[1] -eq 'adaptive_ml.cli') { "adaptive-ml $($Arguments[2])" } else { $Command }
        throw "$Stage ($operation) exited with code $code. $detail Log: $log"
    }
}

function Invoke-Cli($Stage, [string[]]$Arguments, $ExpectedError, $FailureOutput) {
    Invoke-Step $Stage { Invoke-Logged $Stage python (@('-m', 'adaptive_ml.cli') + $Arguments) $ExpectedError $FailureOutput }
}

function Invoke-FitCli($Stage, [string[]]$Arguments) {
    $progressPath = Join-Path $run.Logs "$Stage-progress.txt"
    Invoke-Step $Stage {
        Invoke-Logged $Stage python (@('-m', 'adaptive_ml.cli') + $Arguments + @('--progress-file', $progressPath)) `
            -ProgressFile $progressPath
    }
}

function Read-T10Config($ConfigPath) {
    Invoke-Cli 'Experiment-Config' @('validate-experiment-config', '--config', $ConfigPath)
    Read-Artifact "$($run.Logs)/Experiment-Config.log"
}

function Invoke-T10Experiment($ConfigPath, $DataRoot, $Baseline, $Destination) {
    $configuration = Read-Artifact "$($run.Logs)/Experiment-Config.log"
    $training = Read-Artifact "$Baseline/manifest.json"
    $split = Read-Artifact "$DataRoot/folds/split_report.json"
    if ($training.configuration_fingerprint -cne $configuration.baseline_training_fingerprint -or
        $training.split_fingerprint -cne $split.fingerprints.split_fingerprint -or
        $training.feature_dataset_fingerprint -cne $split.input_provenance.feature_dataset_fingerprint -or
        $split.split_configuration.actual_n_splits -ne $configuration.resolved_config.tuning.split.outer_folds) {
        throw 'Experiment config, Baseline and T5 bindings do not match.'
    }
    $null = [IO.Directory]::CreateDirectory($Destination)
    $shared = @('--input', "$DataRoot/features", '--folds', "$DataRoot/folds", '--config', $ConfigPath)
    Invoke-FitCli 'Nested-Training' (@('train-nested') + $shared + @('--out', "$Destination/tuned"))
    $nested = Read-Artifact "$($run.Logs)/Nested-Training.log"
    Invoke-Cli 'Compare-Experiment' (@('compare-experiment') + $shared + @('--baseline', $Baseline,
        '--tuned', "$Destination/tuned", '--expected-tuned-fingerprint', $nested.run_fingerprint,
        '--trusted-local', '--mode', 'both', '--out', "$Destination/comparison"))
    $run.Summary.Add("T10 comparison: $Destination/comparison | Nested fits $($nested.cost.completed_fits)/$($nested.cost.planned_fits)")
}

function Invoke-T10Final($ConfigPath, $Features, $Comparison, $ComparisonFingerprint, $Destination, [string[]]$SelectedModels) {
    Invoke-FitCli 'Final-Tuning' (@('tune-final', '--input', $Features, '--config', $ConfigPath,
        '--comparison', $Comparison, '--expected-comparison-fingerprint', $ComparisonFingerprint,
        '--out', "$Destination/final", '--models') + $SelectedModels)
    $final = Read-Artifact "$($run.Logs)/Final-Tuning.log"
    Invoke-Cli 'Approval-Request' @('request-approval', '--final', "$Destination/final",
        '--expected-final-fingerprint', $final.final_tuning_fingerprint, '--out', "$Destination/approval-request.json")
    $run.Summary.Add("Approval request: $Destination/approval-request.json | Final tuning scores are tuning only")
}

function Get-T10RefitArgs($ConfigPath, $Features, $Comparison, $Final, $Approval, $Fingerprint, $Destination, $Purpose) {
    $arguments = @('refit-approved', '--input', $Features, '--config', $ConfigPath, '--comparison', $Comparison,
        '--final', $Final, '--approval', $Approval, '--purpose', $Purpose, '--out', $Destination)
    if ($Fingerprint) { $arguments += @('--expected-approval-fingerprint', $Fingerprint) }
    $arguments
}

function Invoke-T10Vectors($Bundle, $Destination, $Version, $Stage = 'Approved-Vectors') {
    Invoke-Step $Stage {
        Invoke-Logged $Stage python @('ml/scripts/generate-inference-vectors.py', '--bundle', $Bundle,
            '--bank', 'content/question_bank.json', '--expected-model-version', $Version, '--trusted-local', '--out', $Destination)
    }
}

function Read-Artifact($Path) {
    Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json
}

function Add-LogSummary($Stage) {
    foreach ($line in Get-Content -LiteralPath (Join-Path $run.Logs "$Stage.log") -Encoding UTF8) {
        $run.Summary.Add($line)
    }
}

function Assert-InputFile($Path, $Label) {
    if (!(Test-Path -LiteralPath $Path -PathType Leaf)) { throw "$Label is missing or is not a file." }
}

function Confirm-Environment([switch]$Tests) {
    Invoke-Step 'Environment' {
        $packages = if ($Tests) { ', "pytest"' } else { '' }
        $probe = @'
from importlib.metadata import version
import platform
import sys

if sys.version_info < (3, 11):
    raise SystemExit("Python 3.11+ is required")
print("Python:", platform.python_version())
print("Python executable:", sys.executable)
print("Platform:", platform.platform())
for package in ("numpy", "scipy", "scikit-learn", "joblib", "xgboost"PACKAGES):
    print(package + ":", version(package))
import adaptive_ml.cli
'@
        try { Invoke-Logged 'Environment' python @('-') -InputText $probe.Replace('PACKAGES', $packages) }
        catch { throw "$($_.Exception.Message) Select Python 3.11+ and install the ML project in that environment via test-automatic.ps1." }
        Add-LogSummary 'Environment'
    }
    Invoke-Step 'Dependencies' {
        Invoke-Logged 'Dependencies' python @('-m', 'pip', 'check')
        Add-LogSummary 'Dependencies'
    }
}

function Read-Validation {
    $quality = Read-Artifact "$($run.Directory)/clean/quality_report.json"
    $bank = $quality.bank_fingerprints.PSObject.Properties.Name -join ', '
    $plans = $quality.plan_versions -join ', '
    $run.Summary.Add("Bank: $bank | Plans (bank version): $plans | Validation policy: $($quality.policy_version)")
    $run.Summary.Add("Children: $($quality.children.read) read, $($quality.children.valid) valid")
    $run.Summary.Add("Sessions: $($quality.sessions.read) read, $($quality.sessions.valid) valid, $($quality.sessions.rejected) rejected, $($quality.sessions.pending) pending, $($quality.sessions.deduplicated) deduplicated")
    $run.Summary.Add("Responses: $($quality.responses.read) read, $($quality.responses.valid) valid, $($quality.responses.rejected) rejected, $($quality.responses.pending) pending, $($quality.responses.correct) correct, $($quality.responses.incorrect) incorrect")
    $run.Summary.Add("Formal Round 1 eligible sessions: $($quality.formal_round1_eligible_sessions)")
    $issues = foreach ($issue in $quality.issue_counts.PSObject.Properties) { "$($issue.Name)=$($issue.Value)" }
    $run.Summary.Add("Validation issue counts: $($issues -join ', ')")
    $structural = foreach ($field in $quality.structural_missing.PSObject.Properties) { "$($field.Name)=$($field.Value)" }
    $run.Summary.Add("Structural missingness: $($structural -join ', ')")
    return $quality
}

function Invoke-FeatureSplit($Source, $SplitMode, $OuterFolds = 5) {
    $out = $run.Directory
    Invoke-Cli 'Features' @('features', '--input', "$out/clean", '--source-kind', $Source, '--out', "$out/features")
    $features = Read-Artifact "$out/features/feature_report.json"
    $run.Summary.Add("Features: $($features.feature_row_count) rows, $($features.schema_version), static=$($features.feature_set_dimensions.static), optimized=$($features.feature_set_dimensions.optimized)")
    $run.Summary.Add("Feature dataset fingerprint: $($features.feature_dataset_fingerprint)")
    Invoke-Cli 'Split' @('split', '--input', "$out/features", '--mode', $SplitMode, '--n-splits', "$OuterFolds", '--out', "$out/folds")
    $split = Read-Artifact "$out/folds/split_report.json"
    $run.Summary.Add("Split: $($split.split_configuration.split_mode), $($split.split_configuration.actual_n_splits) folds, $($split.dataset_summary.child_assignment_count) child assignments, $($split.dataset_summary.response_assignment_count) response assignments")
    $run.Summary.Add("Split fingerprint: $($split.fingerprints.split_fingerprint)")
}

function Get-EvaluationArgs($Budget, $Destination, $Mode = 'both', $TrainingPurpose = 'engineering') {
    $out = $run.Directory
    @('evaluate', '--input', "$out/features", '--folds', "$out/folds", '--training', "$out/models-$Budget",
      '--config', "ml/configs/evaluation_$Budget.json", '--purpose', $TrainingPurpose,
      '--mode', $Mode, '--out', $Destination)
}

function Confirm-PipelineFiles([string[]]$Budgets, [switch]$Verify) {
    Invoke-Step 'Inputs' {
        Assert-InputFile 'content/question_bank.json' 'Current question bank'
        Assert-InputFile 'web/src/setup/question-plans.json' 'Current question plans'
        foreach ($budget in $Budgets) {
            Assert-InputFile "ml/configs/training_$budget.json" 'Training config'
            Assert-InputFile "ml/configs/evaluation_$budget.json" 'Evaluation config'
        }
        if ($Verify) { Assert-InputFile 'ml/scripts/_verify-pipeline.py' 'Artifact verifier' }
    }
}

function Invoke-ModelTraining($Budget, $TrainingPurpose = 'engineering') {
    $out = $run.Directory
    Invoke-Cli "Train-$Budget" @('train', '--input', "$out/features", '--folds', "$out/folds",
        '--config', "ml/configs/training_$Budget.json", '--purpose', $TrainingPurpose, '--out', "$out/models-$Budget")
    $training = Read-Artifact "$out/models-$Budget/training_report.json"
    $trainingManifest = Read-Artifact "$out/models-$Budget/manifest.json"
    $run.Summary.Add("Training $Budget fingerprint: $($trainingManifest.training_run_fingerprint)")
    $checks = $training.integrity.PSObject.Properties | ForEach-Object { "$($_.Name)=$($_.Value)" }
    $run.Summary.Add("Training ${Budget} integrity: $($checks -join ', ')")
}

function Invoke-ModelEvaluation($Budget, [switch]$Verify, $TrainingPurpose = 'engineering') {
    $out = $run.Directory
    Invoke-ModelTraining $Budget $TrainingPurpose
    $evaluation = "$out/evaluation-$Budget"
    Invoke-Cli "Evaluate-$Budget" (Get-EvaluationArgs $Budget $evaluation 'both' $TrainingPurpose)
    if ($Verify) {
        Invoke-Step "Verify-$Budget" {
            Invoke-Logged "Verify-$Budget" python @('ml/scripts/_verify-pipeline.py', 'evaluation', $out, $Budget, $evaluation)
            Add-LogSummary "Verify-$Budget"
        }
    }
    $report = Read-Artifact "$evaluation/evaluation_report.json"
    $run.Summary.Add("Evaluation ${Budget}: $(@($report.model_ids).Count) models, $($report.outer_fold_count) folds, $($report.verified_fold_model_count) verified fold models, $($report.evaluated_oof_count) Sequential OOF, $($report.cold_start.prediction_count) Cold-start predictions")
    foreach ($support in $report.cold_start.support_by_k) {
        $run.Summary.Add("Cold-start k=$($support.k): $($support.child_count) children, $($support.session_count) sessions, $($support.row_count) Q6-Q10 responses per model")
    }
    $run.Summary.Add("Scope complete: $($report.requested_scope_complete) | Six models: $($report.six_model_coverage) | Shared XGBoost policy: $($report.xgboost_shared_policy_verified)")
    $run.Summary.Add("Formal research evaluation eligible: $($report.formal_evaluation_eligible) ($($report.eligibility_reasons -join ', '))")
    $run.Summary.Add("Evaluation fingerprint: $($report.evaluation_run_fingerprint)")
    $run.Summary.Add("Child-level bootstrap: $($report.bootstrap.replicates) replicates, seed $($report.bootstrap.seed), $($report.bootstrap.interval_row_count) pooled metric and paired intervals, $($report.bootstrap.calibration_interval_row_count) calibration intervals")
    $run.Summary.Add("Offline HTML, CSV and SVG report: $evaluation/$($report.presentation.entrypoint)")
    foreach ($name in 'sequential_metrics.jsonl', 'cold_start_metrics.jsonl') {
        $pooled = Get-Content -LiteralPath "$evaluation/$name" -Encoding UTF8 |
            ForEach-Object { $_ | ConvertFrom-Json } | Where-Object scope -eq 'pooled'
        foreach ($group in $pooled | Group-Object k) {
            $first = $group.Group[0]
            $heading = if ($null -eq $first.k) { 'Sequential' } else { "Cold-start k=$($first.k)" }
            $run.Summary.Add($heading)
            $run.Summary.Add('Model                      AUC      LogLoss  Brier    Accuracy ECE')
            foreach ($model in $report.model_ids) {
                $metrics = @{}
                foreach ($row in $group.Group | Where-Object model_id -eq $model) { $metrics[$row.metric] = $row.value }
                $values = foreach ($metric in 'roc_auc', 'log_loss', 'brier_score', 'accuracy', 'ece') {
                    if ($null -eq $metrics[$metric]) { '  N/A  ' } else { '{0,7:F4}' -f $metrics[$metric] }
                }
                $run.Summary.Add(('{0,-25} {1}' -f $model, ($values -join '  ')))
            }
        }
    }
    $run.Summary.Add("Evaluation artifacts: $evaluation")
}
