$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'release-evidence.ps1')

function Invoke-SelectionFixture($Action, $Mode) {
    if ($Action -ne 'test') { throw 'Unexpected action' }
    $global:LASTEXITCODE = 0
    switch ($Mode) {
        'empty' { return }
        'zero' { '0 of 0 tests passed'; return }
        'partial' { '2 of 3 tests passed'; return }
        'duplicate' { '3 of 3 tests passed' }
        'error' { $global:LASTEXITCODE = 1 }
    }
    '3 of 3 tests passed'
}

Test-AlulaSelection Invoke-SelectionFixture valid 3
foreach ($mode in 'empty','zero','partial','duplicate','error') {
    try {
        Test-AlulaSelection Invoke-SelectionFixture $mode 3
        throw "Unexpected success for $mode"
    } catch {
        if ($_.Exception.Message -cne "Unconfirmed selection in $mode") { throw }
    }
}
$global:LASTEXITCODE = 0
Write-Output 'PASS selection controls'
