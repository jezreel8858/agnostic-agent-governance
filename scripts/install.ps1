[CmdletBinding()]
param(
    [Parameter(Mandatory)][Alias('Home')][string]$InstallHome,
    [string]$Python = "python",
    [string]$Wheel,
    [string]$Wheelhouse,
    [switch]$WithMcp
)

$ErrorActionPreference = 'Stop'
$arguments = @('-I', '-B', (Join-Path $PSScriptRoot 'install.py'), '--home', $InstallHome)
if ($Wheel) { $arguments += @('--wheel', $Wheel) }
if ($Wheelhouse) { $arguments += @('--wheelhouse', $Wheelhouse) }
if ($WithMcp) { $arguments += '--with-mcp' }
& $Python @arguments
exit $LASTEXITCODE
