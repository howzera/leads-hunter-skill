<#
.SYNOPSIS
  Universal Windows PowerShell installer for Leads Hunter Skill.
.DESCRIPTION
  Installs the Leads Hunter Agent Skill into detected or selected LLM coding
  agents (Claude Code, Codex, Antigravity, Gemini CLI, Cursor, OpenCode,
  GitHub Copilot, Windsurf, Cline, and the ~/.agents standard).
.EXAMPLE
  .\install.ps1 -Detect
  .\install.ps1 -Target "claude,cursor,antigravity"
  .\install.ps1 -All -DryRun
  .\install.ps1 -Prompt
#>
[CmdletBinding()]
param(
    [switch]$List,
    [switch]$Detect,
    [switch]$All,
    [string]$Target = "",
    [string]$Dir = "",
    [ValidateSet("global", "project")]
    [string]$Scope = "global",
    [string]$ProjectDir = ".",
    [string]$HomeDir = "",
    [switch]$Uninstall,
    [switch]$DryRun,
    [switch]$Prompt,
    [string]$Repo = "howzera/leads-hunter-skill",
    [string]$Ref = "main"
)

$ErrorActionPreference = "Stop"

function Build-ForwardArgs {
    $forward = @()
    if ($List) { $forward += "--list" }
    if ($Detect) { $forward += "--detect" }
    if ($All) { $forward += "--all" }
    if ($Target) { $forward += @("--target", $Target) }
    if ($Dir) { $forward += @("--dir", $Dir) }
    if ($Scope) { $forward += @("--scope", $Scope) }
    if ($ProjectDir -and $ProjectDir -ne ".") { $forward += @("--project-dir", $ProjectDir) }
    if ($HomeDir) { $forward += @("--home-dir", $HomeDir) }
    if ($Uninstall) { $forward += "--uninstall" }
    if ($DryRun) { $forward += "--dry-run" }
    if ($Prompt) { $forward += "--prompt" }
    return $forward
}

function Invoke-InstallerFromRoot {
    param([string]$Root)
    $forward = Build-ForwardArgs

    $py = Get-Command python -ErrorAction SilentlyContinue
    if (-not $py) { $py = Get-Command py -ErrorAction SilentlyContinue }
    $nd = Get-Command node -ErrorAction SilentlyContinue

    if ($py) {
        & $py.Source (Join-Path $Root "install.py") @forward
        exit $LASTEXITCODE
    }
    elseif ($nd) {
        & $nd.Source (Join-Path $Root "scripts\install.mjs") @forward
        exit $LASTEXITCODE
    }
    else {
        $dest = Join-Path $HOME ".agents\skills\leads-hunter"
        if ($DryRun) {
            Write-Output "[dry-run] would copy $Root\skills\leads-hunter -> $dest"
            exit 0
        }
        if (Test-Path $dest) { Remove-Item -Recurse -Force $dest }
        New-Item -ItemType Directory -Force -Path (Split-Path $dest) | Out-Null
        Copy-Item -Recurse -Force (Join-Path $Root "skills\leads-hunter") $dest
        Write-Output "Installed (fallback): $dest"
        exit 0
    }
}

$scriptRoot = if ($PSScriptRoot) { $PSScriptRoot } else { (Get-Location).Path }
if ((Test-Path (Join-Path $scriptRoot "install.py")) -and (Test-Path (Join-Path $scriptRoot "skills\leads-hunter"))) {
    Invoke-InstallerFromRoot -Root $scriptRoot
}

if (-not $Repo) {
    Write-Error "Run from a cloned leads-hunter-skill directory or pass -Repo 'owner/leads-hunter-skill'."
    exit 2
}

$tmp = Join-Path ([System.IO.Path]::GetTempPath()) ("leads-hunter-" + [System.Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Force -Path $tmp | Out-Null
try {
    $zipUrl = "https://github.com/$Repo/archive/refs/heads/$Ref.zip"
    $zipPath = Join-Path $tmp "repo.zip"
    Write-Output "Downloading $zipUrl..."
    Invoke-WebRequest -Uri $zipUrl -OutFile $zipPath -UseBasicParsing
    Expand-Archive -Path $zipPath -DestinationPath $tmp -Force
    $extracted = Get-ChildItem -Path $tmp -Directory | Select-Object -First 1
    if (-not $extracted -or -not (Test-Path (Join-Path $extracted.FullName "skills\leads-hunter"))) {
        throw "Downloaded archive does not contain skills\leads-hunter."
    }
    Invoke-InstallerFromRoot -Root $extracted.FullName
}
finally {
    if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue }
}
