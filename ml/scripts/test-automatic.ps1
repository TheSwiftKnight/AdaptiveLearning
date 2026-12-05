<#
.SYNOPSIS
Install or check the selected Python environment and run the complete ML regression.
.PARAMETER SkipInstall
Use the already installed development environment.
.PARAMETER OutputDir
New run directory under an existing parent. Defaults to data/report/automatic/.
.PARAMETER Cleanup
Remove this run's pytest temporary files after success (default).
.PARAMETER KeepTemp
Keep pytest temporary files. Mutually exclusive with -Cleanup.
.EXAMPLE
.\ml\scripts\test-automatic.ps1 -SkipInstall
#>
param([switch]$SkipInstall, [string]$OutputDir, [switch]$Help, [switch]$Cleanup, [switch]$KeepTemp)

if ($Help) { Get-Help $PSCommandPath -Detailed; exit 0 }
. "$PSScriptRoot/_common.ps1"

if ($Cleanup -and $KeepTemp) { throw '-Cleanup and -KeepTemp are mutually exclusive.' }
$retention = @{
    Requested = !$KeepTemp; Status = 'SKIPPED'; Acceptance = 'FAIL'; Retention = 'complete'
    Reason = $(if ($KeepTemp) { 'keep_temp_requested' })
    Allowlist = @('pytest-temp'); Removed = [Collections.Generic.List[string]]::new()
    SuccessRetention = 'evidence_only'; PytestAliases = $true
}

exit (Invoke-Run 'test-automatic' 'repository' 'regression' 'all ML tests' $OutputDir @(
    'Install', 'Environment', 'Dependencies', 'Regression'
) {
    if ($SkipInstall) { $run.Stages['Install'] = 'SKIPPED (selected by user)' }
    else {
        Invoke-Step 'Install' {
            Assert-InputFile 'ml/pyproject.toml' 'ML package configuration'
            Invoke-Logged 'Install' python @('-m', 'pip', 'install', '-e', './ml[dev]')
        }
    }
    Confirm-Environment -Tests
    Invoke-Step 'Regression' {
        $xmlPath = Join-Path $run.Directory 'junit.xml'
        $countPath = Join-Path $run.Logs 'collected.txt'
        $testTemp = Join-Path $run.Directory 'pytest-temp'
        $launcher = @'
import sys
from pathlib import Path
import pytest

class CollectionReport:
    def pytest_collection_finish(self, session):
        Path(sys.argv[1]).write_text(str(session.testscollected or len(session.items)), encoding="utf-8")

sys.exit(pytest.main(sys.argv[2:], plugins=[CollectionReport()]))
'@
        $failure = $null
        try {
            Invoke-Logged 'Regression' python @('-', $countPath, 'ml/tests', '-q',
                '-p', 'no:cacheprovider', '--basetemp', $testTemp, "--junitxml=$xmlPath") -InputText $launcher
        } catch { $failure = $_ }
        if (Test-Path -LiteralPath $xmlPath -PathType Leaf) {
            [xml]$results = Get-Content -LiteralPath $xmlPath -Raw -Encoding UTF8
            $suites = $results.SelectNodes('/testsuites/testsuite | /testsuite')
            $cases = $results.SelectNodes('//testcase')
            $failed = @($results.SelectNodes('//testcase/failure')).Count
            $errors = @($results.SelectNodes('//testcase/error')).Count
            $skipped = @($results.SelectNodes('//testcase/skipped')).Count
            $passed = @($results.SelectNodes('//testcase[not(failure or error or skipped)]')).Count
            $duration = 0.0
            foreach ($suite in $suites) { $duration += [double]$suite.GetAttribute('time') }
            $collected = if (Test-Path -LiteralPath $countPath) { Get-Content -LiteralPath $countPath -Raw } else { 'unavailable' }
            $run.Summary.Add("Tests: $collected collected, $passed passed, $failed failed, $errors errors, $skipped skipped ($duration s)")
            foreach ($case in $cases) {
                foreach ($problem in $case.SelectNodes('failure | error')) {
                    $run.Summary.Add("$($case.GetAttribute('classname')).$($case.GetAttribute('name')): $($problem.GetAttribute('message'))")
                }
            }
            $run.Summary.Add("JUnit XML: $xmlPath")
            if (!$failure -and ($failed -or $errors -or !$passed -and !$skipped)) {
                throw 'pytest result XML does not agree with the successful process exit.'
            }
        } elseif (!$failure) { throw 'pytest did not write its JUnit XML.' }
        if ($failure) { throw $failure }
    }
} 'automatic' '' $retention)
