@echo off
setlocal
set "CL_UPLOAD_SCRIPT=%~f0"
title CareLoop AI - Safe GitHub Upload
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "$raw=Get-Content -LiteralPath $env:CL_UPLOAD_SCRIPT -Raw; $parts=$raw -split '(?m)^#==POWERSHELL_START==\r?\n',2; if($parts.Count -ne 2){throw 'Embedded upload script not found'}; & ([ScriptBlock]::Create($parts[1]))"
set "CL_EXIT=%ERRORLEVEL%"
echo.
if not "%CL_EXIT%"=="0" echo Upload was NOT completed. Review the message above.
if "%CL_EXIT%"=="0" echo Upload script finished successfully.
pause
exit /b %CL_EXIT%
#==POWERSHELL_START==
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

# This script NEVER runs git init/add/commit inside the user's project.
# All preparation and Git operations happen in a temporary COPY.
$root = [System.IO.Path]::GetFullPath((Split-Path -Parent $env:CL_UPLOAD_SCRIPT))
$stagingParent = Join-Path $env:TEMP ('careloop-github-upload-' + [guid]::NewGuid().ToString('N'))
$stage = Join-Path $stagingParent 'project-copy'
$reviewPath = Join-Path $stagingParent 'UPLOAD_REVIEW.txt'

$blockedFolders = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::OrdinalIgnoreCase)
@(
    '.git', 'node_modules', '.venv', 'venv', 'env', '__pycache__',
    '.pytest_cache', '.mypy_cache', '.ruff_cache', '.expo', '.next',
    'dist', 'build', 'coverage', 'out', 'tmp', 'temp', 'logs',
    '.idea', '.vscode', '.gradle', '.turbo', '.cache',
    'backups', 'backup', 'uploads', 'prescriptions', 'private',
    'secrets', 'storage', 'patient_uploads', 'medical_records'
) | ForEach-Object { [void]$blockedFolders.Add($_) }

$blockedNamePatterns = @(
    '*.mp4', '*.mov', '*.avi', '*.mkv', '*.webm', '*.wmv',
    '*.zip', '*.7z', '*.rar', '*.tar', '*.tgz',
    '*.sqlite', '*.sqlite3', '*.db', '*.db-*', '*.dump', '*.bak', '*.backup',
    '*.sql.gz', '*.pem', '*.key', '*.p12', '*.pfx', '*.jks', '*.keystore',
    '*credentials*.json', '*service-account*.json',
    'id_rsa*', 'id_ed25519*', '*.log', '*.pyc', '.DS_Store', 'Thumbs.db',
    '.npmrc', '.pypirc', '.netrc', '*.tfstate*'
)
$included = [System.Collections.Generic.List[object]]::new()
$excluded = [System.Collections.Generic.List[string]]::new()
$maximumSingleFile = 25MB
$maximumTotalSize = 450MB

function Is-BlockedFile([string]$name) {
    $lower = $name.ToLowerInvariant()
    if ($lower -eq '.env') { return $true }
    if ($lower.StartsWith('.env.') -and $lower -notin @('.env.example', '.env.sample', '.env.template')) { return $true }
    foreach ($p in $blockedNamePatterns) {
        if ($name -like $p) { return $true }
    }
    return $false
}

function Scan-Directory([string]$dir) {
    foreach ($file in [System.IO.Directory]::EnumerateFiles($dir)) {
        $info = [System.IO.FileInfo]::new($file)
        $rel = $file.Substring($root.Length).TrimStart([char[]]@('\', '/'))
        if (($info.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
            $excluded.Add("LINK: $rel")
            continue
        }
        if ((Is-BlockedFile $info.Name) -or $info.Length -gt $maximumSingleFile) {
            $excluded.Add("FILE: $rel")
            continue
        }
        $included.Add([pscustomobject]@{ FullPath = $file; Relative = $rel; Size = $info.Length })
    }
    foreach ($sub in [System.IO.Directory]::EnumerateDirectories($dir)) {
        $info = [System.IO.DirectoryInfo]::new($sub)
        $rel = $sub.Substring($root.Length).TrimStart([char[]]@('\', '/'))
        if ($blockedFolders.Contains($info.Name) -or (($info.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0)) {
            $excluded.Add("FOLDER: $rel")
            continue
        }
        Scan-Directory $sub
    }
}

try {
    Write-Host ''
    Write-Host '=== CARELOOP AI / SAFE FIRST-TIME GITHUB UPLOAD V2 ===' -ForegroundColor Cyan
    Write-Host "Project folder: $root"
    Write-Host 'Your ORIGINAL local files and local Git repository will NOT be edited.' -ForegroundColor Green
    Write-Host 'A temporary filtered copy is uploaded instead.'
    Write-Host 'Videos, backups, private data folders and known secret-file types are excluded.'
    Write-Host ''

    if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
        throw 'Git is not installed or not in PATH. Install Git for Windows first.'
    }
    if (-not (Test-Path -LiteralPath (Join-Path $root 'backend')) -or
        -not ((Test-Path -LiteralPath (Join-Path $root 'frontend')) -or (Test-Path -LiteralPath (Join-Path $root 'package.json')))) {
        Write-Warning 'Could not recognize the expected CareLoop project structure. Ensure this CMD is in the project ROOT.'
        $ack = Read-Host 'Type ROOT to confirm this is the intended project folder'
        if ($ack -cne 'ROOT') { throw 'Stopped: source project folder not confirmed.' }
    }

    $url = (Read-Host 'Paste your GitHub repository URL (https://github.com/OWNER/REPO)').Trim()
    if ($url -notmatch '^(https://github\.com/[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+(?:\.git)?/?|git@github\.com:[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+(?:\.git)?)$') {
        throw 'Invalid GitHub URL. Example: https://github.com/yourname/CareLoopAI'
    }

    Write-Host 'Checking GitHub repository access...' -ForegroundColor Cyan
    $refs = @(& git ls-remote $url 2>&1)
    if ($LASTEXITCODE -ne 0) {
        throw 'GitHub is unreachable or access was denied. Check the URL, Git credentials and internet connection.'
    }
    if (@($refs | Where-Object { $_ -match '^[0-9a-fA-F]{40,64}\s+' }).Count -gt 0) {
        throw 'STOPPED SAFELY: GitHub repository already contains commits or tags. This first-upload script will NOT overwrite or merge remote history. Use an EMPTY GitHub repository.'
    }

    Write-Host 'Scanning project (read-only)...' -ForegroundColor Cyan
    Scan-Directory $root
    if ($included.Count -lt 1) { throw 'No uploadable files found.' }
    $total = ($included | Measure-Object -Property Size -Sum).Sum
    if ($total -gt $maximumTotalSize) {
        throw 'Upload size is over the 450 MB safety limit. Remove unnecessary generated content before uploading.'
    }

    # Conservative known-credential scan. NOT a guarantee: user must review manifest.
    $highConfidenceSecret = [regex]::new(
        '(?i)(?:gsk_[A-Za-z0-9]{20,}|sk-or-v1-[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{25,}|github_pat_[A-Za-z0-9_]{20,}|ghp_[A-Za-z0-9]{20,}|hf_[A-Za-z0-9]{25,}|-----BEGIN (?:RSA |OPENSSH |EC |DSA )?PRIVATE KEY-----|postgres(?:ql)?(?:\+psycopg)?://[^\s/:@]+:[^\s/@]+@)'
    )
    $textExt = @('.py', '.js', '.jsx', '.ts', '.tsx', '.json', '.yml', '.yaml', '.toml', '.ini', '.cfg', '.txt', '.md', '.sh', '.ps1', '.cmd', '.sql', '.xml', '.html', '.css', '.env')
    $flagged = [System.Collections.Generic.List[string]]::new()
    foreach ($f in $included) {
        $extension = [System.IO.Path]::GetExtension($f.FullPath).ToLowerInvariant()
        if (($extension -in $textExt -or $f.Relative -match '(?i)\.env\.(example|sample|template)$') -and $f.Size -lt 2MB) {
            try {
                $contents = [System.IO.File]::ReadAllText($f.FullPath)
                if ($highConfidenceSecret.IsMatch($contents)) { $flagged.Add($f.Relative) }
            } catch {
                throw "Could not scan text file: $($f.Relative)"
            }
        }
    }
    if ($flagged.Count -gt 0) {
        # NEVER approve potentially live tokens on the basis of file names or guesses.
        # Exclude only the suspect files from the TEMPORARY upload copy. Their
        # originals remain untouched, and the operator reviews the exclusions.
        Write-Host ''
        Write-Host 'SAFETY NOTICE: these files contain possible credentials:' -ForegroundColor Yellow
        foreach ($relative in $flagged) { Write-Host "  $relative" -ForegroundColor Yellow }
        Write-Host 'They will be EXCLUDED from the GitHub upload copy.' -ForegroundColor Yellow
        Write-Host 'The original files are not edited, moved, or deleted.' -ForegroundColor Green
        Write-Host 'Some may be harmless examples: review them later before publishing.' -ForegroundColor Yellow
        Write-Host ''
        $flaggedSet = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::OrdinalIgnoreCase)
        foreach ($relative in $flagged) {
            [void]$flaggedSet.Add($relative)
            $excluded.Add("POSSIBLE CREDENTIAL (not uploaded): $relative")
        }
        $cleanIncluded = [System.Collections.Generic.List[object]]::new()
        foreach ($f in $included) {
            if (-not $flaggedSet.Contains($f.Relative)) { $cleanIncluded.Add($f) }
        }
        $included = $cleanIncluded
        if ($included.Count -eq 0) { throw 'Nothing safe to upload after excluding flagged files.' }
    }

    New-Item -ItemType Directory -Path $stage -Force | Out-Null
    foreach ($f in $included) {
        $destination = Join-Path $stage $f.Relative
        $parent = Split-Path -Parent $destination
        if (-not (Test-Path -LiteralPath $parent)) { New-Item -ItemType Directory -Path $parent -Force | Out-Null }
        [System.IO.File]::Copy($f.FullPath, $destination, $true)
    }

    # Additional ignore rules apply ONLY to the temporary copy and GitHub upload.
    $ignore = Join-Path $stage '.gitignore'
    $extraIgnore = @'

# Added to the uploaded COPY by CareLoop safe upload script
.env
.env.*
!.env.example
!.env.sample
!.env.template
node_modules/
.venv/
venv/
__pycache__/
.expo/
.next/
dist/
build/
out/
coverage/
backups/
backup/
uploads/
prescriptions/
*.sqlite*
*.db
*.dump
*.bak
*.backup
*.mp4
*.mov
*.mkv
*.zip
*.pem
*.key
*.p12
*.pfx
*.log
'@
    [System.IO.File]::AppendAllText($ignore, $extraIgnore, [System.Text.UTF8Encoding]::new($false))

    Push-Location $stage
    try {
        & git init -q
        if ($LASTEXITCODE -ne 0) { throw 'Temporary git init failed.' }
        $name = (& git config --global --get user.name 2>$null | Out-String).Trim()
        $email = (& git config --global --get user.email 2>$null | Out-String).Trim()
        if (-not $name) { $name = (Read-Host 'Git commit display name').Trim() }
        if (-not $email) { $email = (Read-Host 'Git commit email').Trim() }
        if (-not $name -or $email -notmatch '^\S+@\S+\.\S+$') { throw 'A valid Git name and email are required.' }
        & git config --local user.name $name
        & git config --local user.email $email
        & git add -A
        if ($LASTEXITCODE -ne 0) { throw 'Could not stage temporary project copy.' }
        $tracked = @(& git ls-files)
        $tracked = @($tracked | Where-Object { $_ -ne '' })
        if ($tracked.Count -lt 1) { throw 'No files were staged.' }
        $reviewLines = @(
            'CARELOOP GITHUB UPLOAD - REVIEW BEFORE CONFIRMING',
            "SOURCE (read-only): $root",
            "DESTINATION: $url",
            'No files in your original project are modified.',
            "Staged file count: $($tracked.Count)",
            "Filtered source file count: $($included.Count)",
            "Excluded items: $($excluded.Count)",
            'NOTE: This is a conservative scan, NOT a complete secret/PII audit.',
            'Credential-flagged files were skipped, not modified. Review excluded list below.',
            'Only publish confirmed synthetic/anonymized medical demo data.',
            '', '=== FILES TO UPLOAD ==='
        )
        $reviewLines += $tracked
        $reviewLines += @('', '=== EXCLUDED FILES/FOLDERS ===')
        $reviewLines += $excluded
        [System.IO.File]::WriteAllLines($reviewPath, [string[]]$reviewLines, [System.Text.UTF8Encoding]::new($false))

        Write-Host ''
        Write-Host "Ready: $($tracked.Count) files; excluded $($excluded.Count) items." -ForegroundColor Green
        Write-Host "Review manifest: $reviewPath"
        Write-Host 'Opening review list in Notepad...' -ForegroundColor Cyan
        Start-Process notepad.exe -ArgumentList ('"' + $reviewPath + '"') | Out-Null
        Write-Host ''
        Write-Host 'IMPORTANT: Confirm there is NO real patient data, private document, token or credential.' -ForegroundColor Yellow
        Write-Host 'No original local file has been changed; only the GitHub destination would change.'
        $answer = Read-Host 'If the uploaded file list is safe, type UPLOAD to commit and push (anything else cancels)'
        if ($answer -cne 'UPLOAD') { throw 'Cancelled by user. Nothing was pushed.' }

        & git commit -q -m 'Initial CareLoop AI project upload'
        if ($LASTEXITCODE -ne 0) { throw 'Temporary git commit failed.' }
        & git branch -M main
        if ($LASTEXITCODE -ne 0) { throw 'Unable to set main branch.' }
        & git remote add origin $url
        if ($LASTEXITCODE -ne 0) { throw 'Could not configure temporary GitHub remote.' }

        # Check again before publishing; refuse concurrent remote changes.
        $now = @(& git ls-remote $url 2>&1)
        if ($LASTEXITCODE -ne 0) { throw 'GitHub access check failed before push.' }
        if (@($now | Where-Object { $_ -match '^[0-9a-fA-F]{40,64}\s+' }).Count -gt 0) {
            throw 'STOPPED: GitHub repo is no longer empty. Nothing was pushed.'
        }

        Write-Host 'Uploading to GitHub...' -ForegroundColor Cyan
        & git push -u origin main
        if ($LASTEXITCODE -ne 0) { throw 'Push failed. GitHub may request you to sign in via Git Credential Manager.' }
        Write-Host ''
        Write-Host 'SUCCESS: Initial CareLoop AI project uploaded!' -ForegroundColor Green
        Write-Host "GitHub: $url"
        Write-Host 'Your original local project and its Git history were NOT modified.' -ForegroundColor Green
    } finally {
        Pop-Location
    }
} catch {
    Write-Host ''
    Write-Host ('STOPPED: ' + $_.Exception.Message) -ForegroundColor Red
    exit 1
} finally {
    # Remove generated temporary copy, without touching the source project.
    if (Test-Path -LiteralPath $stagingParent) {
        try { Remove-Item -LiteralPath $stagingParent -Recurse -Force -ErrorAction Stop } catch {
            Write-Warning "Temporary copy could not be removed: $stagingParent"
        }
    }
}
