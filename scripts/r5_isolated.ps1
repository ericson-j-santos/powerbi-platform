param(
 [string]$Archive="$env:LOCALAPPDATA\SIIAC_R5_DEV\SIIAC_R5_DEV_candidata.zip",
 [string]$Digest="413a419ec24c189ad1d29c53e6dfc4de8df1dac8bc647bcb3094d1718a26041e",
 [int]$Expected=152,[int]$Minutes=15
)
$ErrorActionPreference='Stop'
if($env:COMPUTERNAME -ne 'Noteri' -or $env:RUNNER_ENVIRONMENT -ne 'self-hosted'){throw 'NOTERI_REQUIRED'}
if((Get-Process -Id $PID).SessionId -eq 0){throw 'INTERACTIVE_SESSION_REQUIRED'}
$archivePath=@($Archive,"$env:USERPROFILE\Downloads\SIIAC_R5_DEV_candidata.zip" | Where-Object {
 (Test-Path -LiteralPath $_ -PathType Leaf) -and (Get-FileHash -LiteralPath $_).Hash -eq $Digest
}) | Select-Object -First 1
if(!$archivePath){throw 'R5_VERIFIED_ARCHIVE_MISSING'}
$root=Join-Path $env:RUNNER_TEMP ([guid]::NewGuid().ToString())
Expand-Archive -LiteralPath $archivePath -DestinationPath $root
$project=Join-Path $root 'SIIAC.PowerBI\SIIAC_DEV_R5.pbip'
$query=Get-Content -Raw -Encoding UTF8 (Join-Path $root '03_medidas.dax')
$exe="$env:ProgramFiles\Microsoft Power BI Desktop\bin\PBIDesktop.exe"
if(!(Test-Path $exe)){throw 'DESKTOP_MSI_REQUIRED'}
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
function Read-Row([string]$q){
 $rs=$cn.Execute($q)
 try {
  if($rs.EOF){throw 'EMPTY'}
  $row=[ordered]@{}
  foreach($f in $rs.Fields){$row[$f.Name]=$f.Value}
  $rs.MoveNext()
  if(!$rs.EOF){throw 'MULTIPLE_ROWS'}
  return $row
 } finally {$rs.Close()}
}
function MemoryMB {
 $ids=@($app.Id,$engine.ProcessId)
 $list=Get-CimInstance Win32_Process -Filter "Name LIKE 'Microsoft.Mashup%'"
 do {
  $more=@($list | Where-Object {$_.ParentProcessId -in $ids -and $_.ProcessId -notin $ids} | ForEach-Object {$_.ProcessId})
  $ids+=$more
 } while($more.Count)
 [math]::Round(((Get-Process -Id $ids -ErrorAction SilentlyContinue | Measure-Object WorkingSet64 -Sum).Sum/1MB),1)
}
function Read-Stamp {
 $rs=$cn.Execute('SELECT [Name],[RefreshedTime],[State] FROM $SYSTEM.TMSCHEMA_PARTITIONS')
 try {
  while(!$rs.EOF){
   if($rs.Fields.Item('Name').Value -eq 'Fato_Analises' -and $rs.Fields.Item('State').Value -eq 1){return [datetime]$rs.Fields.Item('RefreshedTime').Value}
   $rs.MoveNext()
  }
 } finally {$rs.Close()}
}
$phase='OPEN'
try {
 $app=Start-Process $exe -ArgumentList ('"'+$project+'"') -PassThru
 $limit=(Get-Date).AddMinutes(3)
 do {
  Start-Sleep 3
  $app.Refresh()
  if($app.HasExited){throw 'INSTANCE_CHANGED'}
  $engine=@(Get-CimInstance Win32_Process -Filter "Name='msmdsrv.exe' AND ParentProcessId=$($app.Id)")
 } until(($engine.Count -eq 1 -and $app.MainWindowHandle -ne 0) -or (Get-Date) -gt $limit)
 if($engine.Count -ne 1){throw 'ENGINE'}
 $port=Get-NetTCPConnection -State Listen -OwningProcess $engine.ProcessId | Select-Object -ExpandProperty LocalPort -Unique
 if(@($port).Count -ne 1){throw 'PORT'}
 $phase='CONNECT'
 $cn=New-Object -ComObject ADODB.Connection
 $cn.Open("Provider=MSOLAP;Data Source=localhost:$port;Integrated Security=SSPI")
 $cn.CommandTimeout=90
 $previous=$null
 foreach($pass in 1,2){
  $phase="REFRESH_$pass"
  $stamp=Read-Stamp
  $window=[Windows.Automation.AutomationElement]::FromHandle($app.MainWindowHandle)
  $cond=New-Object Windows.Automation.PropertyCondition([Windows.Automation.AutomationElement]::ControlTypeProperty,[Windows.Automation.ControlType]::Button)
  $btn=@($window.FindAll([Windows.Automation.TreeScope]::Descendants,$cond) | Where-Object {$_.Current.Name -in 'Atualizar','Refresh' -and $_.Current.IsEnabled -and !$_.Current.IsOffscreen})
  if($btn.Count -ne 1){throw 'REFRESH_BUTTON'}
  $before=MemoryMB
  $peak=$before
  $timer=[Diagnostics.Stopwatch]::StartNew()
  $btn[0].GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
  do {
   Start-Sleep 2
   $peak=[math]::Max($peak,(MemoryMB))
   $now=Read-Stamp
   if($timer.Elapsed.TotalMinutes -gt $Minutes){throw 'TIMEOUT'}
  } until($now -and $now -gt $stamp)
  $timer.Stop()
  $after=MemoryMB
  $phase="DAX_$pass"
  $result=Read-Row $query
  if($result.Count -ne $Expected){throw 'COUNT'}
  $audit=Read-Row 'EVALUATE ROW("rows",COUNTROWS(Fato_Analises),"ids",DISTINCTCOUNT(Fato_Analises[id_analise]),"blank",COUNTBLANK(Fato_Analises[id_analise]))'
  if($audit['[rows]'] -le 0 -or $audit['[rows]'] -ne $audit['[ids]'] -or $audit['[blank]'] -gt 0){throw 'KEYS'}
  $snapshot=ConvertTo-Json -InputObject @($result,$audit) -Compress
  Write-Output "pass=$pass secondsToPartition=$($timer.Elapsed.TotalSeconds) rssMB=$before,$peak,$after measures=$($result.Count) rows=$($audit['[rows]'])"
  if($pass -eq 2 -and $previous -cne $snapshot){throw 'REPLAY'}
  $previous=$snapshot
 }
 Write-Output 'REPLAY_ONLY_7_30_AND_INDEPENDENT_REFERENCE_PENDING'
} catch {throw "R5_STOP_$phase"} finally {
 if($cn -and $cn.State -eq 1){$cn.Close()}
 if($app -and !$app.HasExited){[void]$app.CloseMainWindow()}
}
