function Get-AlulaLockEvidence {
    $locks = @(& git ls-tree -r --name-only HEAD -- probes | Where-Object { $_ -cmatch '/nova\.lock\.toml$' })
    if ($LASTEXITCODE -ne 0 -or !$locks.Count) { throw 'No tracked probe locks' }
    & python -IB scripts/check-release-locks.py @locks | Out-Host
    if ($LASTEXITCODE -ne 0) { throw 'Probe dependency mismatch' }
    foreach ($path in (@('oracle.pin', 'nova.lock.toml') + $locks)) {
        "$path $((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash)"
    }
}

function Test-AlulaSelection([string]$Program, [string]$Suite, [int]$Count) {
    $lines = @(& $Program test $Suite)
    $code = $LASTEXITCODE
    $lines | Out-Host
    if ($code -ne 0 -or !$lines.Count -or $lines[-1] -cne "$Count of $Count tests passed" -or
        @($lines | Where-Object { $_ -cmatch 'tests passed$' }).Count -ne 1) {
        throw "Unconfirmed selection in $Suite"
    }
}
