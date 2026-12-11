#Requires -Version 5.1
<#
.SYNOPSIS
    把 ipynb2pdf 安装为 DSH 用户级 skill。
.PARAMETER SkillsDir
    DSH skill 根目录，默认 ~/.dsh/skills。
.EXAMPLE
    .\install.ps1
    .\install.ps1 -SkillsDir D:\dsh\.dsh\skills
#>
param(
    [string]$SkillsDir = (Join-Path $env:USERPROFILE ".dsh\skills")
)

$ErrorActionPreference = "Stop"
$source = Join-Path $PSScriptRoot "skills\ipynb2pdf"
if (-not (Test-Path (Join-Path $source "SKILL.md"))) {
    throw "找不到 skills\ipynb2pdf\SKILL.md，请在仓库根目录运行本脚本。"
}

New-Item -ItemType Directory -Force $SkillsDir | Out-Null
$target = Join-Path $SkillsDir "ipynb2pdf"

if (Test-Path $target) {
    Write-Host "更新已有安装：$target"
    Remove-Item $target -Recurse -Force
}

New-Item -ItemType Directory -Force $target | Out-Null
Copy-Item (Join-Path $source "*") $target -Recurse -Force

# 引擎与 SKILL.md 需在同一目录，skill 才能直接调用
Copy-Item (Join-Path $PSScriptRoot "engine\ipynb2pdf.py") $target -Force

Write-Host "已安装到 $target"
Write-Host "验证：python `"$target\ipynb2pdf.py`" --help"
