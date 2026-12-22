param(
    [string]$JobId = "20260731_144819",
    [string]$JobRoot = "E:\demo\demo\runs\gui_jobs",
    [string]$DatasetTrain = "C:\Users\your_user\Desktop\YOLO\datasets\organized\我的项目\images\train",
    [string]$ConversionWorkspace = "E:\ONNX",
    [string]$Container = "pulsar2",
    [string]$PythonExe = "E:\anaconda3\envs\yolov11\python.exe",
    [string]$ModelName = "",
    [switch]$PrepareOnly
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$NewImageCount = 53
$OldImageCount = 35
$CalibrationImageCount = $NewImageCount + $OldImageCount
$NewPrefix = "capture_20260731_"
$CalibrationFolderName = "JPEGImages_60new"
$JobDirectory = Join-Path $JobRoot $JobId
$StatusPath = Join-Path $JobDirectory "status.json"
$ToolRoot = $PSScriptRoot
$ProjectRoot = (Resolve-Path (Join-Path $ToolRoot "..\..")).Path
$FormalModelRoot = Join-Path $ProjectRoot "models\maixcam2"
$CalibrationRoot = Join-Path $ConversionWorkspace $CalibrationFolderName

if ([string]::IsNullOrWhiteSpace($ModelName)) {
    $ModelName = "steel_ball_job_$JobId"
}
if ($ModelName -notmatch '^[A-Za-z0-9_-]+$') {
    throw "ModelName may contain only letters, digits, underscores, and hyphens"
}

function Require-Path([string]$Path, [string]$Description) {
    if (-not (Test-Path -LiteralPath $Path)) {
        throw "$Description does not exist: $Path"
    }
}

function Select-Evenly([System.IO.FileInfo[]]$Items, [int]$Count) {
    if ($Items.Count -lt $Count) {
        throw "not enough images: have $($Items.Count), need $Count"
    }
    $ordered = @($Items | Sort-Object Name)
    $selected = for ($index = 0; $index -lt $Count; $index++) {
        $sourceIndex = [Math]::Floor(($index + 0.5) * $ordered.Count / $Count)
        $ordered[$sourceIndex]
    }
    return @($selected)
}

function Prepare-CalibrationSet {
    Require-Path $DatasetTrain "training image directory"
    $validExtensions = @(".jpg", ".jpeg", ".png")
    $allImages = @(
        Get-ChildItem -LiteralPath $DatasetTrain -File |
            Where-Object { $validExtensions -contains $_.Extension.ToLowerInvariant() }
    )
    $newImages = @($allImages | Where-Object { $_.BaseName.StartsWith($NewPrefix) })
    $oldImages = @($allImages | Where-Object { -not $_.BaseName.StartsWith($NewPrefix) })

    $selectedNew = Select-Evenly $newImages $NewImageCount
    $selectedOld = Select-Evenly $oldImages $OldImageCount
    $selected = @($selectedNew + $selectedOld)

    $resolvedWorkspace = [System.IO.Path]::GetFullPath($ConversionWorkspace).TrimEnd('\')
    $resolvedCalibration = [System.IO.Path]::GetFullPath($CalibrationRoot)
    if (-not $resolvedCalibration.StartsWith($resolvedWorkspace + '\')) {
        throw "unsafe calibration target: $resolvedCalibration"
    }
    if ((Split-Path -Leaf $resolvedCalibration) -ne $CalibrationFolderName) {
        throw "unexpected calibration folder name: $resolvedCalibration"
    }

    if (Test-Path -LiteralPath $resolvedCalibration) {
        Remove-Item -LiteralPath $resolvedCalibration -Recurse -Force
    }
    New-Item -ItemType Directory -Path $resolvedCalibration | Out-Null

    foreach ($image in $selected) {
        Copy-Item -LiteralPath $image.FullName -Destination $resolvedCalibration
    }

    $manifest = foreach ($image in $selectedNew) {
        [pscustomobject]@{ group = "new"; file = $image.Name; source = $image.FullName }
    }
    $manifest += foreach ($image in $selectedOld) {
        [pscustomobject]@{ group = "old"; file = $image.Name; source = $image.FullName }
    }
    $manifest | Export-Csv -LiteralPath (Join-Path $resolvedCalibration "calibration_manifest.csv") -NoTypeInformation -Encoding UTF8

    $copiedImages = @(
        Get-ChildItem -LiteralPath $resolvedCalibration -File |
            Where-Object { $validExtensions -contains $_.Extension.ToLowerInvariant() }
    )
    if ($copiedImages.Count -ne $CalibrationImageCount) {
        throw "calibration copy failed: $($copiedImages.Count) != $CalibrationImageCount"
    }
    Write-Host "Calibration ready: $NewImageCount new + $OldImageCount old = $CalibrationImageCount"
    Write-Host "Calibration directory: $resolvedCalibration"
}

Prepare-CalibrationSet
if ($PrepareOnly) {
    Write-Host "Preparation complete; conversion was not started."
    exit 0
}

Require-Path $StatusPath "training job status"
$status = Get-Content -Raw -LiteralPath $StatusPath | ConvertFrom-Json
if ($status.state -ne "complete" -or $status.phase -ne "complete") {
    throw "training job $JobId is not complete: state=$($status.state), phase=$($status.phase)"
}
if (-not $status.artifacts.best_pt) {
    throw "completed job does not report artifacts.best_pt"
}

$BestPt = [string]$status.artifacts.best_pt
Require-Path $BestPt "best checkpoint"
$jobCreated = [DateTime]::Parse([string]$status.created_at)
$weightInfo = Get-Item -LiteralPath $BestPt
if ($weightInfo.LastWriteTime -lt $jobCreated) {
    throw "best.pt predates this job: $($weightInfo.LastWriteTime) < $jobCreated"
}
if ($weightInfo.Length -lt 1MB) {
    throw "best.pt is unexpectedly small: $($weightInfo.Length) bytes"
}

Require-Path $PythonExe "YOLO export Python"
Require-Path $ConversionWorkspace "Pulsar2 workspace"
Require-Path (Join-Path $ToolRoot "export_raw_yolo11.py") "raw-head exporter"

$OnnxPath = Join-Path $ConversionWorkspace "$ModelName.onnx"
& $PythonExe (Join-Path $ToolRoot "export_raw_yolo11.py") $BestPt $OnnxPath --height 256 --width 320
if ($LASTEXITCODE -ne 0) {
    throw "raw YOLO11 ONNX export failed with exit code $LASTEXITCODE"
}
Require-Path $OnnxPath "raw-head ONNX"

$supportFiles = @(
    "convert_raw_calibrated.sh",
    "Config.raw-head.json",
    "extract_onnx.py",
    "pack_calibration.py"
)
foreach ($name in $supportFiles) {
    Copy-Item -LiteralPath (Join-Path $ToolRoot $name) -Destination (Join-Path $ConversionWorkspace $name) -Force
}

$dockerCommand = Get-Command docker -ErrorAction Stop
$containerRunning = (& $dockerCommand.Source inspect -f '{{.State.Running}}' $Container 2>$null)
if ($LASTEXITCODE -ne 0) {
    throw "Docker container does not exist: $Container"
}
if (($containerRunning | Select-Object -Last 1).Trim() -ne "true") {
    & $dockerCommand.Source start $Container | Out-Host
    if ($LASTEXITCODE -ne 0) {
        throw "failed to start Docker container: $Container"
    }
}

& $dockerCommand.Source exec $Container bash -lc "cd /data && test -f '$ModelName.onnx' && test -d '$CalibrationFolderName'"
if ($LASTEXITCODE -ne 0) {
    throw "container /data is not mapped to the prepared conversion workspace"
}

$conversionLog = Join-Path $ConversionWorkspace "$ModelName-conversion.log"
& $dockerCommand.Source exec $Container bash -c "cd /data && bash convert_raw_calibrated.sh '$ModelName' '$CalibrationFolderName' '$CalibrationImageCount' 'Config.raw-head.json'" 2>&1 |
    Tee-Object -LiteralPath $conversionLog
if ($LASTEXITCODE -ne 0) {
    throw "Pulsar2 conversion failed; see $conversionLog"
}

$ConvertedNpu = Join-Path $ConversionWorkspace "out\${ModelName}_npu.axmodel"
$ConvertedVnpu = Join-Path $ConversionWorkspace "out\${ModelName}_vnpu.axmodel"
Require-Path $ConvertedNpu "NPU axmodel"
Require-Path $ConvertedVnpu "VNPU axmodel"
if ((Get-Item $ConvertedNpu).Length -lt 1MB -or (Get-Item $ConvertedVnpu).Length -lt 1MB) {
    throw "one or both converted axmodel files are unexpectedly small"
}

Require-Path $FormalModelRoot "formal MaixCAM2 model directory"
Require-Path (Join-Path $FormalModelRoot "steel_ball.mud") "formal MUD file"
$backupRoot = Join-Path $FormalModelRoot ("backup_" + (Get-Date -Format "yyyyMMdd_HHmmss"))
New-Item -ItemType Directory -Path $backupRoot | Out-Null
foreach ($name in @("steel_ball.mud", "steel_ball_npu.axmodel", "steel_ball_vnpu.axmodel")) {
    $source = Join-Path $FormalModelRoot $name
    if (Test-Path -LiteralPath $source) {
        Copy-Item -LiteralPath $source -Destination $backupRoot
    }
}

Copy-Item -LiteralPath $ConvertedNpu -Destination (Join-Path $FormalModelRoot "steel_ball_npu.axmodel") -Force
Copy-Item -LiteralPath $ConvertedVnpu -Destination (Join-Path $FormalModelRoot "steel_ball_vnpu.axmodel") -Force

$receipt = [ordered]@{
    job_id = $JobId
    completed_at = [string]$status.completed_at
    source_best_pt = $BestPt
    source_best_pt_modified = $weightInfo.LastWriteTime.ToString("o")
    calibration_new = $NewImageCount
    calibration_old = $OldImageCount
    calibration_total = $CalibrationImageCount
    onnx = $OnnxPath
    npu_sha256 = (Get-FileHash -Algorithm SHA256 -LiteralPath $ConvertedNpu).Hash
    vnpu_sha256 = (Get-FileHash -Algorithm SHA256 -LiteralPath $ConvertedVnpu).Hash
    backup = $backupRoot
    deployed_at = (Get-Date).ToString("o")
}
$receipt | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $FormalModelRoot "conversion_receipt.json") -Encoding UTF8

Write-Host "MaixCAM2 conversion and deployment complete."
Write-Host "Formal model directory: $FormalModelRoot"
Write-Host "Previous model backup: $backupRoot"
