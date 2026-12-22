param(
    [string]$JobId = "20260731_144819",
    [string]$ConversionWorkspace = "E:\ONNX",
    [string]$Container = "pulsar2",
    [string]$PythonExe = "E:\anaconda3\envs\yolov11\python.exe",
    [string]$ModelName = "",
    [switch]$PrepareOnly
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$organizedRoot = "C:\Users\your_user\Desktop\YOLO\datasets\organized"
$newPrefix = "capture_20260731_"
$minimumNewImages = 53

$datasetCandidates = @(
    Get-ChildItem -LiteralPath $organizedRoot -Directory | ForEach-Object {
        $candidate = Join-Path $_.FullName "images\train"
        if (Test-Path -LiteralPath $candidate) {
            $newCount = @(
                Get-ChildItem -LiteralPath $candidate -File |
                    Where-Object { $_.BaseName.StartsWith($newPrefix) }
            ).Count
            if ($newCount -ge $minimumNewImages) {
                [pscustomobject]@{ Path = $candidate; NewCount = $newCount }
            }
        }
    }
)

if ($datasetCandidates.Count -ne 1) {
    throw "expected one compatible dataset, found $($datasetCandidates.Count)"
}

$coreScript = Join-Path $PSScriptRoot "convert_after_training.ps1"
$arguments = @{
    JobId = $JobId
    DatasetTrain = [string]$datasetCandidates[0].Path
    ConversionWorkspace = $ConversionWorkspace
    Container = $Container
    PythonExe = $PythonExe
    ModelName = $ModelName
    PrepareOnly = $PrepareOnly
}

& $coreScript @arguments
