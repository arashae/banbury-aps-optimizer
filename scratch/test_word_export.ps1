$ErrorActionPreference = 'Stop'
$wd = New-Object -ComObject Word.Application
$wd.Visible = $false
$wd.DisplayAlerts = 0
try {
  $d = $wd.Documents.Add()
  $d.Content.Text = 'Hello PDF'
  $out = Join-Path (Resolve-Path 'scratch').Path 'simple_word_export.pdf'
  Write-Output 'exporting simple document'
  $d.ExportAsFixedFormat($out, 17)
  Write-Output $out
  $d.Close(0)
} finally {
  $wd.Quit()
}
