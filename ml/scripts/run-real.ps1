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
    [switch]$Fixture, [string]$OutputDir, [switch]$Help
)

if ($Help) { Get-Help $PSCommandPath -Detailed; exit 0 }
. "$PSScriptRoot/_common.ps1"
$caller = Get-Location
$source = if ($Fixture) { 'fixture' } else { 'real' }
$budgetName = $Budget.ToLowerInvariant()

exit (Invoke-Run 'run-real' $source $Purpose "$budgetName / $SplitMode split" $OutputDir @(
    'Research-Gate', 'Inputs', 'Export', 'Environment', 'Dependencies', 'Ingest', 'Validate',
    'Eligibility', 'Features', 'Split', "Train-$budgetName", "Evaluate-$budgetName", "Verify-$budgetName"
) {
    $run.Summary.Add("Input source: local $source JSON ($Format format); provenance manifest supplied: $([bool]$Manifest)")
    $run.Summary.Add('Formal research evaluation eligible: False (T7 research protocol pending team decisions)')
    if ($Purpose -eq 'research') {
        $run.Overall = 'BLOCKED'
        throw 'Research-Gate: T7 research protocol is pending team decisions.'
    }
    $run.Stages['Research-Gate'] = 'SKIPPED (engineering purpose)'
    Confirm-PipelineFiles @($budgetName) -Verify
    $paths = @{}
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
    Confirm-Environment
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
    Invoke-FeatureSplit $source $SplitMode.ToLowerInvariant()
    Invoke-ModelEvaluation $budgetName -Verify
} 'real' "-$budgetName" $null @($InputPath, $Manifest))
