# SPDX-FileCopyrightText: 2026 Apostolos Bouzalas
# SPDX-License-Identifier: MIT

<#
Mixamo -> Detis converter.

mixamo_to_detis.bat starts this script with the folders dropped onto it. It then:
1. Reads config.ini for the tool paths and the height (see README.md).
2. Checks the tools and the dropped folders, and finds the character folders (folders of Mixamo FBXs).
3. For each character, creates <folder>\<folder name>_detis and its png subfolder.
4. Runs Blender with mixamo_to_detis.py on the character folder. It exports only the FBXs that changed.
5. Runs GIMP with png_to_dds_gimp.py on the png images that need a new .dds.
6. Prints a summary and saves the whole output to mixamo_to_detis.log next to this file.
#>

Start-Transcript -LiteralPath (Join-Path $PSScriptRoot 'mixamo_to_detis.log') | Out-Null

$droppedPaths = @($args)

# Read and write numbers with a dot, so that Desired_Character_Height from config (default 1.80)
# is perfectly fine to read whatever language Windows is set to.
$dotNumbers = [System.Globalization.CultureInfo]::InvariantCulture

function StopWithError([string]$message)
{
    Write-Host "ERROR: $message" -ForegroundColor Red
    exit 1
}

function TestFolderHasFbx([string]$folder)
{
    $fbxFiles = @(Get-ChildItem -LiteralPath $folder -File | Where-Object { $_.Extension -eq '.fbx' })
    return $fbxFiles.Count -gt 0
}

# Checks before any work below.
# Each one stops the script, except the GIMP one, which asks.

# Something was dropped, go check.
if ($droppedPaths.Count -eq 0)
{
    Write-Host "Usage: drop a character folder (a folder of Mixamo FBXs), or a folder of character folders, onto mixamo_to_detis.bat."
    exit 1
}

# Stop if config.ini is missing. Read its Name = value lines and skip ; and # comments.
$configPath = Join-Path $PSScriptRoot 'config.ini'
if (-not (Test-Path -LiteralPath $configPath -PathType Leaf))
{
    StopWithError "config.ini not found. Copy config.example.ini to config.ini next to it and set the values."
}
$config = @{}
foreach ($line in Get-Content -LiteralPath $configPath -Encoding UTF8)
{
    $line = $line.Trim()
    $equalsAt = $line.IndexOf('=')
    if ($line.StartsWith(';') -or $line.StartsWith('#') -or $equalsAt -lt 1)
    {
        continue
    }
    $name = $line.Substring(0, $equalsAt).Trim()
    $value = $line.Substring($equalsAt + 1).Trim().Trim('"', "'")
    $config[$name] = $value
}

# If config.ini Blender_Path doesn't point to a file, just stop.
$blenderExe = $config['Blender_Path']
if (-not $blenderExe -or -not (Test-Path -LiteralPath $blenderExe -PathType Leaf))
{
    StopWithError "Blender not found at Blender_Path '$blenderExe'. Set it in config.ini."
}

# Stop if a dropped path is not a folder.
# Keep each one as a full path, which Blender needs.
$droppedFolders = @()
foreach ($path in $droppedPaths)
{
    if (-not (Test-Path -LiteralPath $path -PathType Container))
    {
        StopWithError "Folder not found: $path"
    }
    $droppedFolders += (Resolve-Path -LiteralPath $path).ProviderPath
}

# If config.ini Desired_Character_Height is not a positive number, just stop.
$height = 0.0
$isNumber = [double]::TryParse([string]$config['Desired_Character_Height'], [System.Globalization.NumberStyles]::Float, $dotNumbers, [ref]$height)
if (-not $isNumber -or -not ($height -gt 0) -or [double]::IsInfinity($height))
{
    StopWithError "Desired_Character_Height in config.ini must be a positive number, e.g. 1.80."
}
$heightText = $height.ToString($dotNumbers)

# If config.ini Gimp_Path does not point to a file, ask whether to go on without the .dds step.
$gimpExe = $config['Gimp_Path']
$gimpFound = $gimpExe -and (Test-Path -LiteralPath $gimpExe -PathType Leaf)
if (-not $gimpFound)
{
    Write-Host "WARNING: GIMP not found at Gimp_Path '$gimpExe'. The .png textures will not be converted. Turn them into .dds by hand." -ForegroundColor Yellow
    $answer = Read-Host "Continue? (y/n)"
    if ("$answer".Trim() -notmatch '^y')
    {
        exit 1
    }
}


# Find the character folders.
# Each holds one character's FBXs: its mesh and its animations.
# A dropped folder with no FBXs is searched one level down for character folders.

$characterFolders = @()
foreach ($folder in $droppedFolders)
{
    if (TestFolderHasFbx $folder)
    {
        $characterFolders += $folder
        continue
    }
    $subfolders = @(Get-ChildItem -LiteralPath $folder -Directory | Where-Object { TestFolderHasFbx $_.FullName } | ForEach-Object { $_.FullName })
    if ($subfolders.Count -eq 0)
    {
        Write-Host "WARNING: no FBX files in $folder or its subfolders. Skipped." -ForegroundColor Yellow
    }
    $characterFolders += $subfolders
}
$characterFolders = @($characterFolders | Select-Object -Unique)

# Last check that at least one character was found.
if ($characterFolders.Count -eq 0) { StopWithError "Nothing to convert." }

# Convert steps through one call per character and its animations.
# They read $blenderExe, $heightText and $gimpExe from the checks above, and the two script paths below.

$blenderScript = Join-Path $PSScriptRoot 'mixamo_to_detis.py'
$gimpScript = Join-Path $PSScriptRoot 'png_to_dds_gimp.py'

# Runs Blender on the character folder. mixamo_to_detis.py lists its FBXs and exports only the stale ones.
# Returns @{ Ok; Exported; Skipped }. Ok is false when Blender fails.
function ConvertWithBlender([string]$characterFolder, [string]$outputFolder)
{
    $blenderArgs = @('-b', '--factory-startup', '--python-exit-code', '1', '--python', $blenderScript, '--',
        '--input', $characterFolder, '--output', $outputFolder, '--height', $heightText)

    # Show Blender's output live and keep it to read the [result] line.
    # stderr lines arrive as error records: take their message as the text.
    # The FBX importer's version line and 'Short' property warning are hidden.
    $blenderOutput = & $blenderExe $blenderArgs 2>&1 |
        ForEach-Object {
            if ($_ -is [System.Management.Automation.ErrorRecord])
            {
                $outputLine = $_.Exception.Message
            }
            else
            {
                $outputLine = "$_"
            }
            if ($outputLine -notmatch "^FBX version: \d+$|^WARNING: User property type 'Short' is not supported$")
            {
                Write-Host $outputLine
                $outputLine
            }
        }
    if ($LASTEXITCODE -ne 0)
    {
        Write-Host "FAILED: Blender exited with code $LASTEXITCODE." -ForegroundColor Red
        return @{ Ok = $false; Exported = 0; Skipped = 0 }
    }

    # mixamo_to_detis.py ends with a line like "[result] exported 3 skipped 1".
    $resultPattern = '^\[result\] exported (\d+) skipped (\d+)'
    $resultLine = @($blenderOutput) -match $resultPattern | Select-Object -Last 1
    if ($resultLine -match $resultPattern)
    {
        return @{ Ok = $true; Exported = [int]$Matches[1]; Skipped = [int]$Matches[2] }
    }
    Write-Host "FAILED: Blender gave no [result] line." -ForegroundColor Red
    return @{ Ok = $false; Exported = 0; Skipped = 0 }
}

# Finds the *_albedo and *_normal images in the png folder whose .dds is missing or not newer.
# Others (e.g. Mixamo *_specular: Detis materials have no specular map slot) are ignored.
# Returns @{ Files; Skipped }.
function FindImagesToConvert([string]$outputFolder)
{
    $pngFolder = Join-Path $outputFolder 'png'
    $imagesToConvert = @()
    $skippedCount = 0
    foreach ($image in Get-ChildItem -LiteralPath $pngFolder -File | Sort-Object Name)
    {
        if ($image.Extension -notin '.png', '.tga', '.jpg', '.jpeg', '.tif', '.tiff')
        {
            continue
        }
        if ($image.BaseName -notmatch '_(albedo|normal)$')
        {
            Write-Host "ignore $($image.Name)"
            continue
        }
        $ddsPath = Join-Path $outputFolder ($image.BaseName + '.dds')
        $ddsIsUpToDate = (Test-Path -LiteralPath $ddsPath -PathType Leaf) -and (Get-Item -LiteralPath $ddsPath).LastWriteTimeUtc -gt $image.LastWriteTimeUtc
        if ($ddsIsUpToDate)
        {
            Write-Host "skipped $($image.Name) (up to date)"
            $skippedCount++
            continue
        }
        $imagesToConvert += $image.FullName
    }
    return @{ Files = $imagesToConvert; Skipped = $skippedCount }
}

# Runs GIMP to turn the images into .dds files in the output folder.
# Returns @{ Converted; Failed }, or $null when GIMP gave no result.
function ConvertWithGimp($imageFiles, [string]$outputFolder)
{
    $gimpLogPath = Join-Path $outputFolder 'png_to_dds.log'
    # | can't appear in a Windows path, so it separates the files.
    $env:DDS_FILES = $imageFiles -join '|'
    $env:DDS_OUT_DIR = $outputFolder
    $env:DDS_LOG = $gimpLogPath
    # --quit is required: without it gimp-console stays running after the batch command.
    $gimpCommand = "exec(open(r'$gimpScript', encoding='utf-8').read())"
    $gimpArgs = @('-i', '-n', '--quit', '--batch-interpreter=python-fu-eval', '-b', "`"$gimpCommand`"")
    Start-Process -FilePath $gimpExe -NoNewWindow -Wait -ArgumentList $gimpArgs

    $gimpOutput = @()
    if (Test-Path -LiteralPath $gimpLogPath)
    {
        $gimpOutput = @(Get-Content -LiteralPath $gimpLogPath -Encoding UTF8)
        Remove-Item -LiteralPath $gimpLogPath
    }
    $gimpOutput | ForEach-Object { Write-Host $_ }

    # The png_to_dds_gimp.py log ends with a line like "done: 2 converted, 0 failed".
    $resultPattern = '^done: (\d+) converted, (\d+) failed'
    $resultLine = $gimpOutput -match $resultPattern | Select-Object -Last 1
    if ($resultLine -match $resultPattern)
    {
        return @{ Converted = [int]$Matches[1]; Failed = [int]$Matches[2] }
    }
    return $null
}

# ---- Convert

$summaryLines = @()
$failedCharacters = @()

foreach ($characterFolder in $characterFolders)
{
    $outputFolder = Join-Path $characterFolder ((Split-Path -Leaf $characterFolder) + '_detis')
    Write-Host ""
    Write-Host "=== $characterFolder" -ForegroundColor Cyan
    # Creates <name>_detis too. Does nothing if they exist.
    [void][System.IO.Directory]::CreateDirectory((Join-Path $outputFolder 'png'))

    $blender = ConvertWithBlender $characterFolder $outputFolder
    if (-not $blender.Ok)
    {
        $summaryLines += "  ${characterFolder}: failed in Blender"
        $failedCharacters += $characterFolder
        continue
    }
    $exportedCount = $blender.Exported
    $skippedCount = $blender.Skipped
    $ddsFailedCount = 0
    $gimpNote = ''

    if ($gimpFound)
    {
        $images = FindImagesToConvert $outputFolder
        $skippedCount += $images.Skipped
        if ($images.Files.Count -gt 0)
        {
            $gimp = ConvertWithGimp $images.Files $outputFolder
            if ($gimp)
            {
                $exportedCount += $gimp.Converted
                $ddsFailedCount = $gimp.Failed
                if ($ddsFailedCount -gt 0)
                {
                    $failedCharacters += $characterFolder
                }
            }
            else
            {
                Write-Host "FAILED: GIMP gave no result." -ForegroundColor Red
                $failedCharacters += $characterFolder
                $gimpNote = ' (GIMP gave no result)'
            }
        }
    }
    $summaryLines += "  ${characterFolder}: exported $exportedCount, skipped $skippedCount, failed $ddsFailedCount$gimpNote"
}

# ---- Summary

Write-Host ""
Write-Host "Summary:"
$summaryLines | ForEach-Object { Write-Host $_ }
if ($failedCharacters.Count -gt 0)
{
    Write-Host "Failed characters:" -ForegroundColor Red
    $failedCharacters | ForEach-Object { Write-Host "  $_" -ForegroundColor Red }
}
Stop-Transcript | Out-Null
if ($failedCharacters.Count -gt 0) { exit 1 }
