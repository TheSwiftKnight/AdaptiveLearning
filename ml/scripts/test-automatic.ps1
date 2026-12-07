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
.PARAMETER Scope
All (default) runs the complete regression. Experiment runs the targeted T10 tests.
.EXAMPLE
.\ml\scripts\test-automatic.ps1 -SkipInstall
#>
param([switch]$SkipInstall, [string]$OutputDir, [switch]$Help, [switch]$Cleanup, [switch]$KeepTemp,
    [ValidateSet('All','Experiment')][string]$Scope = 'All')

if ($Help) { Get-Help $PSCommandPath -Detailed; exit 0 }
. "$PSScriptRoot/_common.ps1"

if ($Cleanup -and $KeepTemp) { throw '-Cleanup and -KeepTemp are mutually exclusive.' }
$retention = @{
    Requested = !$KeepTemp; Status = 'SKIPPED'; Acceptance = 'FAIL'; Retention = 'complete'
    Reason = $(if ($KeepTemp) { 'keep_temp_requested' })
    Allowlist = @('pytest-temp'); Removed = [Collections.Generic.List[string]]::new()
    SuccessRetention = 'evidence_only'
}

$testPaths = if ($Scope -eq 'Experiment') {
    @('ml/tests/test_experiment_config.py', 'ml/tests/test_nested_training.py',
      'ml/tests/test_experiment_handoff.py', 'ml/tests/test_experiment_cli.py')
} else { @('ml/tests') }
exit (Invoke-Run 'test-automatic' 'repository' 'regression' "$Scope ML tests" $OutputDir @(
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
        $progressPath = Join-Path $run.Logs 'pytest-progress.txt'
        $testTemp = Join-Path $run.Directory 'pytest-temp'
        $launcher = @'
import sys
from pathlib import Path
import pytest

class RegressionProgress:
    def __init__(self):
        self.total = self.done = self.passed = self.failed = self.errors = 0
        self.reports = {}

    def snapshot(self):
        with Path(sys.argv[2]).open("a", encoding="ascii") as stream:
            stream.write(f"{self.done} {self.total} {self.passed} {self.failed} {self.errors}\n")

    def pytest_collection_finish(self, session):
        self.total = session.testscollected or len(session.items)
        Path(sys.argv[1]).write_text(str(self.total), encoding="utf-8")
        self.snapshot()

    def pytest_runtest_logreport(self, report):
        self.reports.setdefault(report.nodeid, []).append(report)

    def pytest_runtest_logfinish(self, nodeid):
        reports = self.reports.pop(nodeid, ())
        failed = any(report.failed and report.when == "call" for report in reports)
        errors = any(report.failed and report.when != "call" for report in reports)
        skipped = any(report.skipped for report in reports)
        self.done += 1
        self.failed += failed
        self.errors += errors
        self.passed += not (failed or errors or skipped)
        self.snapshot()

sys.exit(pytest.main(sys.argv[3:], plugins=[RegressionProgress()]))
'@
        $failure = $null
        try {
            Invoke-Logged 'Regression' python (@('-', $countPath, $progressPath) + $testPaths + @('-q',
                '-p', 'no:cacheprovider', '--basetemp', $testTemp, "--junitxml=$xmlPath")) `
                -InputText $launcher -ProgressFile $progressPath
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
