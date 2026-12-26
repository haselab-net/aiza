# AI座 同期 (段3: この PC の ~\.claude ⇄ AI座 の devbox。Windows 用。the deployment notes)
#
#   powershell -ExecutionPolicy Bypass -File aiza-sync.ps1 setup <AI座 のホスト> <端末の ID>   はじめに一度
#   powershell -ExecutionPolicy Bypass -File aiza-sync.ps1                                    同期する
#
# することは aiza-sync.sh と同じです(読める短い台本。自分で書き換えたり、更新を取ってきたりはしません)。
#  1. AI座 に「どの種類を、どの作業を同期するか」を聞く(この PC の作業の名前だけを送る)
#  2. その種類・作業のファイルだけについて、道・大きさ・sha256 の一覧を送る(中身は送らない)
#  3. AI座 が欲しいと言った物(一覧にある物だけ)を tar.gz にして、その時だけの受け口へ送る
#  4. AI座 の画面であなたがファイルごとに許した物だけを下ろす(段3b。初めはオフ。PC の物が前のままのときだけ、
#     前の物は %APPDATA%\aiza-sync\backups\ に残す)。ほかに PC へ書くことはしません。鍵は %APPDATA%\aiza-sync\ に本人だけが読める形で置き、
# 画面・ログ・コマンドの引数には出しません。リンク(ReparsePoint)はたどりません。
param([string]$Mode = "run", [string]$HostName = "", [string]$Dev = "")
$ErrorActionPreference = "Stop"
Set-StrictMode -Version 2

$Conf = Join-Path $env:APPDATA "aiza-sync"
$Cl = Join-Path $env:USERPROFILE ".claude"
$MaxFiles = 20000
$NameRe = '^([A-Za-z0-9_-][A-Za-z0-9._-]{0,119}/){0,7}[A-Za-z0-9_-][A-Za-z0-9._-]{0,119}$'
$Uuid = '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'
$ConvRe = "^projects/[A-Za-z0-9-]+/($Uuid\.jsonl|$Uuid/(subagents|tool-results)/[A-Za-z0-9._-]{1,120}(/[A-Za-z0-9._-]{1,120})?)$"
$Utf8 = New-Object System.Text.UTF8Encoding $false

function Clean($t) { return ($t -replace '[\p{Cc}]', '') }    # AI座's words to the terminal: no control characters
function Die($m) { [Console]::Error.WriteLine("aiza-sync: $m"); exit 1 }
function IsLink($p) {
    $i = Get-Item -LiteralPath $p -Force -ErrorAction SilentlyContinue
    return ($null -ne $i) -and (($i.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0)
}
function NoLink($rel) {        # no link anywhere on the way from ~\.claude to it, and a plain file
    $p = $Cl
    if (IsLink $p) { return $false }
    foreach ($seg in $rel.Split('/')) {
        $p = Join-Path $p $seg
        if (IsLink $p) { return $false }
    }
    return (Test-Path -LiteralPath $p -PathType Leaf)
}
function OwnerOnly($path) {    # only this user may read it
    $acl = Get-Acl -LiteralPath $path
    $acl.SetAccessRuleProtection($true, $false)
    foreach ($r in @($acl.Access)) { [void]$acl.RemoveAccessRule($r) }
    $me = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
    $acl.AddAccessRule((New-Object System.Security.AccessControl.FileSystemAccessRule($me, "FullControl", "Allow")))
    Set-Acl -LiteralPath $path -AclObject $acl
}
function Files($dir) {         # plain files under ~\.claude\$dir, never through a link -> "a/b/c" names
    $out = New-Object System.Collections.Generic.List[string]
    $stack = New-Object System.Collections.Generic.Stack[string]
    $root = Join-Path $Cl $dir
    if (-not (Test-Path -LiteralPath $root -PathType Container) -or (IsLink $root)) { return ,$out }
    $stack.Push($root)
    while ($stack.Count -gt 0 -and $out.Count -lt $MaxFiles) {
        foreach ($i in Get-ChildItem -LiteralPath $stack.Pop() -Force -ErrorAction SilentlyContinue) {
            if (($i.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { continue }
            if ($i.PSIsContainer) { $stack.Push($i.FullName) }
            else { $out.Add($i.FullName.Substring($Cl.Length + 1).Replace('\', '/')) }
        }
    }
    return ,$out
}

if ($Mode -eq "setup") {
    if ($HostName -notmatch '^[A-Za-z0-9.-]{1,200}(:[0-9]{1,5})?$') { Die "ホストの名前の形が違います" }
    if ($Dev -notmatch '^[0-9a-f]{32}$') { Die "端末の ID の形が違います(画面の32文字)" }
    if ((Test-Path -LiteralPath $Conf) -and (IsLink $Conf)) { Die "$Conf がリンクです" }
    New-Item -ItemType Directory -Force -Path $Conf | Out-Null
    OwnerOnly $Conf
    $sec = Read-Host -AsSecureString "AI座 の画面に出た鍵を貼って Enter を押してください(画面には出ません)"
    $b = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
    try { $key = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($b) } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($b) }
    if ($key -notmatch '^[A-Za-z0-9_-]{20,100}$') { Die "鍵の形が違います(もう一度貼ってください)" }
    $tmp = Join-Path $Conf (".auth." + [guid]::NewGuid().ToString("N"))
    [IO.File]::WriteAllText($tmp, $key, $Utf8)
    $key = $null
    OwnerOnly $tmp
    Move-Item -Force -LiteralPath $tmp -Destination (Join-Path $Conf "auth")
    [IO.File]::WriteAllText((Join-Path $Conf "conf"), "host=$HostName`ndev=$Dev`n", $Utf8)
    Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $Conf "cache")
    Write-Host "できました。同期するときは: powershell -ExecutionPolicy Bypass -File $PSCommandPath"
    exit 0
}
if ($Mode -ne "run") { Die "使い方: aiza-sync.ps1 setup <ホスト> <端末の ID> / aiza-sync.ps1" }

$authPath = Join-Path $Conf "auth"
if (-not (Test-Path -LiteralPath $authPath) -or (IsLink $authPath)) { Die "先に setup をしてください" }
$cf = [IO.File]::ReadAllLines((Join-Path $Conf "conf"))
$HostName = ($cf | Where-Object { $_ -like "host=*" } | Select-Object -First 1).Substring(5)
$Dev = ($cf | Where-Object { $_ -like "dev=*" } | Select-Object -First 1).Substring(4)
if ($HostName -notmatch '^[A-Za-z0-9.-]{1,200}(:[0-9]{1,5})?$' -or $Dev -notmatch '^[0-9a-f]{32}$') { Die "設定の形が違います" }
if (-not (Test-Path -LiteralPath $Cl -PathType Container) -or (IsLink $Cl)) { Die "~\.claude がありません(またはリンクです)" }
$Url = "https://$HostName/agents/sync/$Dev/manifest"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

function Ask($text) {          # the list -> its answer's lines
    $h = @{ Authorization = "Bearer " + [IO.File]::ReadAllText($authPath).Trim() }
    try {
        $r = Invoke-WebRequest -UseBasicParsing -Method Post -Uri $Url -Headers $h -ContentType "text/plain; charset=utf-8" `
            -Body $Utf8.GetBytes($text) -TimeoutSec 300
    } catch {
        Die ("AI座 が断りました(またはつながりません): " + $_.Exception.Message)
    }
    $body = if ($r.Content -is [byte[]]) { $Utf8.GetString($r.Content) } else { [string]$r.Content }
    $lines = $body -split "`n" | ForEach-Object { $_.TrimEnd("`r") }
    $lines | Where-Object { $_ -like "SAY`t*" } | ForEach-Object { Write-Host ("AI座: " + (Clean $_.Substring(4))) }
    return $lines
}

# 1. what may be read (only the projects' names go)
$projects = @()
$pdir = Join-Path $Cl "projects"
if ((Test-Path -LiteralPath $pdir -PathType Container) -and -not (IsLink $pdir)) {
    $projects = @(Get-ChildItem -LiteralPath $pdir -Directory -Force | Where-Object {
            (($_.Attributes -band [IO.FileAttributes]::ReparsePoint) -eq 0) -and ($_.Name -cmatch '^[A-Za-z0-9-]{1,200}$')
        } | Select-Object -First 500 | ForEach-Object { $_.Name })
}
$plines = ($projects | ForEach-Object { "P`t$_`t`t" }) -join "`n"
$ans = Ask ("V`t1`nQ`n" + $plines + "`n")
$kinds = @($ans | Where-Object { $_ -like "KIND`t*" } | ForEach-Object { $_.Substring(5) })
$tied = @($ans | Where-Object { $_ -like "TIED`t*" } | ForEach-Object { $_.Substring(5) } | Where-Object { $_ -cmatch '^[A-Za-z0-9-]{1,200}$' })
if ($kinds.Count -eq 0) { Write-Host "同期する種類がまだ選ばれていません(AI座 の設定の「🧳 同期」で選んでください)"; exit 0 }

# 2. the files of those kinds and projects (names first)
$names = New-Object System.Collections.Generic.List[string]
if ($kinds -contains "claude_md") { $names.Add("CLAUDE.md") }
foreach ($k in "skills", "commands", "agents", "rules") { if ($kinds -contains $k) { $names.AddRange((Files $k)) } }
foreach ($p in $tied) {
    if ($kinds -contains "memory") {
        foreach ($f in (Files "projects/$p/memory")) { if ($f -cmatch "^projects/$p/memory/[^/]+\.md$") { $names.Add($f) } }
    }
    if ($kinds -contains "convs") {
        foreach ($f in (Files "projects/$p")) { if ($f -cmatch $ConvRe) { $names.Add($f) } }
    }
}
$names = @($names | Where-Object { ($_ -cmatch $NameRe) -and ($_ -notlike "skills/synced/*") -and (NoLink $_) } | Select-Object -First $MaxFiles)

# sha256 only of what changed since the last run
$cachePath = Join-Path $Conf "cache"
$cache = @{}
if (Test-Path -LiteralPath $cachePath) {
    foreach ($l in [IO.File]::ReadAllLines($cachePath)) { $f = $l.Split("`t"); if ($f.Count -eq 4) { $cache[$f[3]] = $f } }
}
$now = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
$rows = New-Object System.Collections.Generic.List[string]
$list = New-Object System.Text.StringBuilder
[void]$list.Append("V`t1`n" + $plines + "`n")
foreach ($n in $names) {
    $fi = Get-Item -LiteralPath (Join-Path $Cl $n) -Force
    $mt = [DateTimeOffset]::new($fi.LastWriteTimeUtc).ToUnixTimeSeconds()
    $sz = $fi.Length
    $c = $cache[$n]
    if ($c -and $c[0] -eq "$mt" -and $c[1] -eq "$sz") { $sha = $c[2] }
    else { $sha = (Get-FileHash -Algorithm SHA256 -LiteralPath $fi.FullName).Hash.ToLower() }
    $rows.Add("$mt`t$sz`t$sha`t$n")
    $big = if ($n -match '^projects/.*\.jsonl$') { 300MB } else { 50MB }
    if ($sz -gt $big) { continue }
    [void]$list.Append("F`t$sha`t$sz`t$n`n")
    if ($now - $mt -lt 60) { [void]$list.Append("B`t$n`n") }    # written in the last 60 s: left this time
}
[IO.File]::WriteAllLines($cachePath, [string[]]$rows, $Utf8)
$listed = @{}
foreach ($n in $names) { $listed[$n] = $true }
$ans = Ask $list.ToString()

# 3. what is wanted (only what this list had), to the one-use receiver
function Upload {
$want = @($ans | Where-Object { $_ -like "WANT`t*" } | ForEach-Object { $_.Substring(5) } | Where-Object { $listed.ContainsKey($_) -and (NoLink $_) })
if ($want.Count -eq 0) { Write-Host "送る物はありません"; return }
$recv = ($ans | Where-Object { $_ -like "RECV`t*" } | Select-Object -First 1)
$rkey = ($ans | Where-Object { $_ -like "KEY`t*" } | Select-Object -First 1)
if (-not $recv -or -not $rkey) { Die "受け口がありません" }
$recv = $recv.Substring(5); $rkey = $rkey.Substring(4)
if ($recv -notmatch ("^https://" + [regex]::Escape($HostName) + "/agents/movein/[0-9a-f]{32}$")) { Die "受け口の形が違います" }
if ($rkey -notmatch '^[A-Za-z0-9_-]{20,100}$') { Die "受け口の鍵の形が違います" }
$work = Join-Path ([IO.Path]::GetTempPath()) ("aiza-sync-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $work | Out-Null
try {
    $sendList = Join-Path $work "send.txt"
    [IO.File]::WriteAllLines($sendList, [string[]]$want, $Utf8)
    $tgz = Join-Path $work "up.tgz"
    Push-Location $Cl
    try { & tar.exe -czf $tgz -T $sendList; if ($LASTEXITCODE -ne 0) { Die "tar.gz を作れませんでした" } } finally { Pop-Location }
    $size = (Get-Item -LiteralPath $tgz).Length
    if ($size -gt 1GB) { Die "1 GB を超えました。種類か作業を減らしてください" }
    Write-Host "送ります: $($want.Count) 個($size バイト)"
    try {
        $r = Invoke-WebRequest -UseBasicParsing -Method Post -Uri $recv -Headers @{ Authorization = "Bearer $rkey" } `
            -ContentType "application/gzip" -InFile $tgz -TimeoutSec 3600
    } catch {
        Die ("送れませんでした: " + $_.Exception.Message)
    }
    $rkey = $null
    $body = if ($r.Content -is [byte[]]) { $Utf8.GetString($r.Content) } else { [string]$r.Content }
    foreach ($l in ($body -split "`n")) {
        $l = $l.TrimEnd("`r")
        if ($l -like "SAY`t*") { Write-Host ("AI座: " + (Clean $l.Substring(4))) }
        if ($l -like "OK`t*") { Write-Host ("sha256 の頭8桁: " + (Clean $l.Substring(3))) }
    }
} finally {
    Remove-Item -Recurse -Force -LiteralPath $work -ErrorAction SilentlyContinue
}
}

# 4. 段3b: what the person let go down on the AI座 screen (each file by its sha256). One is written only where
# the PC still has what it had (or nothing), never through a link (ReparsePoint), to a temporary file in its own
# folder first (then moved); the one it replaces is kept in %APPDATA%\aiza-sync\backups\. 200 files, 5 MB each.
$DownRe = '^(CLAUDE\.md|(skills|commands|agents|rules)/.+|projects/[A-Za-z0-9-]+/memory/[A-Za-z0-9._-]+\.md)$'
function Hash($p) { return (Get-FileHash -Algorithm SHA256 -LiteralPath $p).Hash.ToLower() }
function DownOne($n, $sha, $size, $old, $rel, $getUrl, $gkey, $stamp) {
    if ($n -notmatch '^[0-9]{1,3}$' -or $sha -notmatch '^[0-9a-f]{64}$' -or $old -notmatch '^([0-9a-f]{64}|-)$') { return $false }
    if ($size -notmatch '^[0-9]{1,8}$' -or [int64]$size -gt 5MB) { return $false }
    if ($rel -cnotmatch $NameRe -or $rel -cnotmatch $DownRe) { return $false }
    $segs = $rel.Split('/')
    $k = if ($rel -eq "CLAUDE.md") { "claude_md" } elseif ($segs[0] -eq "projects") { "memory" } else { $segs[0] }
    if ($kinds -notcontains $k) { return $false }
    if ($k -eq "memory" -and $tied -notcontains $segs[1]) { return $false }
    $d = $Cl
    for ($i = 0; $i -lt $segs.Count - 1; $i++) {
        $d = Join-Path $d $segs[$i]
        if (IsLink $d) { Write-Host "リンクなので書きません: $rel"; return $false }
        if (-not (Test-Path -LiteralPath $d)) { New-Item -ItemType Directory -Path $d | Out-Null }
        if (-not (Test-Path -LiteralPath $d -PathType Container) -or (IsLink $d)) { return $false }
    }
    $t = Join-Path $d $segs[-1]
    if (IsLink $t) { Write-Host "リンクなので書きません: $rel"; return $false }
    if ($old -eq "-") {
        if (Test-Path -LiteralPath $t) { Write-Host "PC にもう在るので書きません: $rel"; return $false }
    } elseif (-not (Test-Path -LiteralPath $t -PathType Leaf) -or (Hash $t) -ne $old) {
        Write-Host "PC で変わったので書きません: $rel"; return $false
    }
    $tmp = Join-Path $d (".aiza-sync." + [guid]::NewGuid().ToString("N"))
    try {
        Invoke-WebRequest -UseBasicParsing -Uri "$getUrl/$n" -Headers @{ Authorization = "Bearer $gkey" } -OutFile $tmp -TimeoutSec 600
        if ((Get-Item -LiteralPath $tmp).Length -ne [int64]$size -or (Hash $tmp) -ne $sha -or (IsLink $t)) { throw "not the one approved" }
    } catch {
        Remove-Item -Force -LiteralPath $tmp -ErrorAction SilentlyContinue
        Write-Host "受け取れませんでした: $rel"
        return $false
    }
    if (Test-Path -LiteralPath $t -PathType Leaf) {
        $b = Join-Path (Join-Path (Join-Path $Conf "backups") $stamp) ($rel.Replace('/', '\'))
        New-Item -ItemType Directory -Force -Path (Split-Path $b) | Out-Null
        Copy-Item -LiteralPath $t -Destination $b
    }
    Move-Item -Force -LiteralPath $tmp -Destination $t
    Write-Host "下ろしました: $rel"
    return $true
}
function Download {
    $gets = @($ans | Where-Object { $_ -like "GET`t*" } | Select-Object -First 200)
    if ($gets.Count -eq 0) { return }
    $getUrl = ($ans | Where-Object { $_ -like "GETURL`t*" } | Select-Object -First 1)
    $gkey = ($ans | Where-Object { $_ -like "GETKEY`t*" } | Select-Object -First 1)
    if (-not $getUrl -or -not $gkey) { Die "下ろす口がありません" }
    $getUrl = $getUrl.Substring(7); $gkey = $gkey.Substring(7)
    if ($getUrl -notmatch ("^https://" + [regex]::Escape($HostName) + "/agents/sync/$Dev/file/[0-9a-f]{32}$")) { Die "下ろす口の形が違います" }
    if ($gkey -notmatch '^[A-Za-z0-9_-]{20,100}$') { Die "下ろす口の鍵の形が違います" }
    $stamp = (Get-Date).ToString("yyyyMMdd-HHmmss")
    $got = 0; $left = 0
    foreach ($g in $gets) {
        $f = $g.Substring(4).Split("`t")
        $ok = $false
        if ($f.Count -eq 5) {
            try { $ok = DownOne $f[0] $f[1] $f[2] $f[3] $f[4] $getUrl $gkey $stamp } catch { $ok = $false }
        }
        if ($ok) { $got++ } else { $left++ }
    }
    Write-Host "下ろした物 $got、下ろさなかった物 $left"
}

Upload
Download
