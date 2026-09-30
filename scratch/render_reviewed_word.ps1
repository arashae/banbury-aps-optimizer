$ErrorActionPreference = 'Stop'
$docPath = (Resolve-Path 'model_revised_reviewed_FA.docx').Path
$pdfPath = Join-Path (Resolve-Path 'scratch').Path 'model_revised_reviewed_FA.pdf'
$word = $null
$doc = $null
try {
    Write-Output 'starting Word'
    $word = New-Object -ComObject Word.Application
    Write-Output 'Word started'
    $word.Visible = $false
    $word.DisplayAlerts = 0
    $word.AutomationSecurity = 3
    Write-Output 'opening document'
    $doc = $word.Documents.Open($docPath, $false, $true)
    Write-Output 'document opened'
    $doc.ExportAsFixedFormat($pdfPath, 17)
    Write-Output 'PDF exported'
    Write-Output $pdfPath
}
finally {
    if ($doc -ne $null) { $doc.Close(0) }
    if ($word -ne $null) { $word.Quit() }
}
