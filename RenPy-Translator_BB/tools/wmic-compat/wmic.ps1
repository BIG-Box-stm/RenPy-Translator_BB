# WMIC compatibility shim for RenPy-Translator_BB
# Windows PowerShell 5.1; read-only WMI queries only.
# Supported grammar (initial version):
#   wmic <alias> get <Property[,Property...]> [/value | /format:csv]
#   wmic path <Win32_Class> get <Property[,Property...]> [/value | /format:csv]
#   Optional: where "WQL filter"
#   Optional: list brief|full for a small set of common aliases.

$ErrorActionPreference = 'Stop'
$cliArgs = @($args | ForEach-Object { [string]$_ })

# WMIC traditionally writes text in the active OEM code page. This matters for
# legacy Python 2 callers that capture stdout as bytes.
try {
    $oemPage = [System.Globalization.CultureInfo]::CurrentCulture.TextInfo.OEMCodePage
    if ($oemPage -gt 0) {
        [Console]::OutputEncoding = [System.Text.Encoding]::GetEncoding($oemPage)
    }
} catch {
    # Keep the PowerShell host's default encoding if the OEM page is unavailable.
}

function Write-ShimError {
    param([string]$Message, [int]$Code = 2)
    [Console]::Error.WriteLine(('WMIC compatibility shim: ' + $Message))
    exit $Code
}

function ConvertTo-WmicText {
    param($Value)
    if ($null -eq $Value) { return '' }

    if ($Value -is [datetime]) {
        try {
            return [System.Management.ManagementDateTimeConverter]::ToDmtfDateTime($Value)
        } catch {
            return $Value.ToString('yyyyMMddHHmmss.ffffff+000')
        }
    }

    if ($Value -is [bool]) {
        if ($Value) { return 'TRUE' }
        return 'FALSE'
    }

    if ($Value -is [array]) {
        $parts = @()
        foreach ($part in $Value) { $parts += (ConvertTo-WmicText $part) }
        return ($parts -join ';')
    }

    return ([string]$Value -replace "`r", ' ' -replace "`n", ' ')
}

function Escape-CsvField {
    param([string]$Text)
    if ($null -eq $Text) { $Text = '' }
    if ($Text.Contains('"')) { $Text = $Text.Replace('"', '""') }
    if ($Text.Contains(',') -or $Text.Contains('"') -or $Text.Contains("`r") -or $Text.Contains("`n")) {
        return ('"' + $Text + '"')
    }
    return $Text
}

function Write-TableOutput {
    param([string[]]$Properties, [object[]]$Rows)

    if ($Properties.Count -eq 1) {
        [Console]::Out.WriteLine($Properties[0])
        foreach ($row in $Rows) {
            [Console]::Out.WriteLine([string]$row[0])
        }
        return
    }

    $widths = @()
    for ($i = 0; $i -lt $Properties.Count; $i++) {
        $w = $Properties[$i].Length
        foreach ($row in $Rows) {
            if ($null -ne $row[$i] -and ([string]$row[$i]).Length -gt $w) {
                $w = ([string]$row[$i]).Length
            }
        }
        $widths += [Math]::Min($w, 80)
    }

    $headerParts = @()
    for ($i = 0; $i -lt $Properties.Count; $i++) {
        $headerParts += $Properties[$i].PadRight($widths[$i])
    }
    [Console]::Out.WriteLine(($headerParts -join '  ').TrimEnd())

    foreach ($row in $Rows) {
        $parts = @()
        for ($i = 0; $i -lt $Properties.Count; $i++) {
            $text = [string]$row[$i]
            if ($text.Length -gt $widths[$i]) { $text = $text.Substring(0, $widths[$i]) }
            $parts += $text.PadRight($widths[$i])
        }
        [Console]::Out.WriteLine(($parts -join '  ').TrimEnd())
    }
}

if ($cliArgs.Count -eq 0 -or $cliArgs -contains '/?' -or $cliArgs -contains '-?') {
    [Console]::Out.WriteLine('WMIC compatibility shim (read-only subset)')
    [Console]::Out.WriteLine('Usage: wmic <alias> get <Property[,Property...]> [/value | /format:csv]')
    [Console]::Out.WriteLine('       wmic path <Win32_Class> get <Property[,Property...]> [/value | /format:csv]')
    [Console]::Out.WriteLine('Supported queries: local WMI GET/LIST only; no remote nodes or write operations.')
    exit 0
}

$aliases = @{
    'process'              = 'Win32_Process'
    'cpu'                  = 'Win32_Processor'
    'os'                   = 'Win32_OperatingSystem'
    'computersystem'       = 'Win32_ComputerSystem'
    'bios'                 = 'Win32_BIOS'
    'baseboard'            = 'Win32_BaseBoard'
    'logicaldisk'          = 'Win32_LogicalDisk'
    'diskdrive'            = 'Win32_DiskDrive'
    'physicalmemory'       = 'Win32_PhysicalMemory'
    'pagefile'             = 'Win32_PageFileUsage'
    'pagefileset'          = 'Win32_PageFileSetting'
    'service'              = 'Win32_Service'
    'nic'                  = 'Win32_NetworkAdapter'
    'nicconfig'            = 'Win32_NetworkAdapterConfiguration'
    'sounddev'             = 'Win32_SoundDevice'
    'desktopmonitor'       = 'Win32_DesktopMonitor'
    'printer'              = 'Win32_Printer'
    'startup'              = 'Win32_StartupCommand'
    'useraccount'          = 'Win32_UserAccount'
    'qfe'                  = 'Win32_QuickFixEngineering'
    'environment'          = 'Win32_Environment'
    'videocontroller'      = 'Win32_VideoController'
    'computersystemproduct'= 'Win32_ComputerSystemProduct'
}

$briefProperties = @{
    'Win32_Process' = @('Name', 'ProcessId', 'ParentProcessId', 'ThreadCount', 'WorkingSetSize')
    'Win32_Processor' = @('Name', 'NumberOfCores', 'NumberOfLogicalProcessors', 'MaxClockSpeed')
    'Win32_OperatingSystem' = @('Caption', 'Version', 'OSArchitecture', 'BuildNumber')
    'Win32_ComputerSystem' = @('Name', 'Manufacturer', 'Model', 'SystemType', 'TotalPhysicalMemory')
    'Win32_LogicalDisk' = @('DeviceID', 'FileSystem', 'FreeSpace', 'Size', 'VolumeName')
    'Win32_Service' = @('Name', 'DisplayName', 'State', 'StartMode')
    'Win32_VideoController' = @('Name', 'AdapterRAM', 'DriverVersion')
}

# Extract supported output switches. Other switches are rejected explicitly so
# that the shim does not silently pretend to implement full WMIC semantics.
$format = 'table'
$useValue = $false
$useAll = $false
$tokens = New-Object System.Collections.Generic.List[string]
foreach ($arg in $cliArgs) {
    if ($arg -match '(?i)^/format:([^:]+)') {
        $format = $Matches[1].ToLowerInvariant()
    }
    elseif ($arg -match '(?i)^/value$') {
        $useValue = $true
    }
    elseif ($arg -match '(?i)^/all$') {
        $useAll = $true
    }
    elseif ($arg.StartsWith('/')) {
        Write-ShimError ("switch not supported in this version: {0}" -f $arg)
    }
    else {
        $tokens.Add($arg)
    }
}

if ($format -notin @('table', 'csv', 'list')) {
    Write-ShimError ("output format not supported: {0}. Supported: table, csv, list." -f $format)
}
if ($format -eq 'list') { $useValue = $true }
if ($format -eq 'csv' -and $useValue) {
    Write-ShimError 'Use either /value or /format:csv, not both.'
}

# Locate GET or LIST verb.
$verbIndex = -1
$verb = ''
for ($i = 0; $i -lt $tokens.Count; $i++) {
    if ($tokens[$i] -ieq 'get' -or $tokens[$i] -ieq 'list') {
        $verbIndex = $i
        $verb = $tokens[$i].ToLowerInvariant()
        break
    }
}
if ($verbIndex -lt 0) {
    Write-ShimError 'only GET and LIST read-only queries are supported. Example: wmic process get Name,ProcessId'
}

$sourceTokens = @()
if ($verbIndex -gt 0) { $sourceTokens = @($tokens.GetRange(0, $verbIndex).ToArray()) }
if ($sourceTokens.Count -eq 0) { Write-ShimError 'WMI alias or path class is missing.' }

$className = $null
if ($sourceTokens[0] -ieq 'path') {
    if ($sourceTokens.Count -lt 2) { Write-ShimError 'class name is missing after PATH.' }
    $className = $sourceTokens[1]
    if ($className -notmatch '^(?i:(Win32|CIM)_[A-Za-z0-9_]+)$') {
        Write-ShimError 'PATH accepts only local Win32_* or CIM_* classes in this version.'
    }
}
else {
    $aliasName = $sourceTokens[0].ToLowerInvariant()
    if ($aliasName -eq 'product') {
        Write-ShimError 'the Win32_Product alias is intentionally disabled: querying it can trigger Windows Installer consistency checks.'
    }
    if (-not $aliases.ContainsKey($aliasName)) {
        Write-ShimError ("unknown or unsupported WMIC alias: {0}" -f $sourceTokens[0])
    }
    $className = $aliases[$aliasName]
}

# Optional WQL WHERE clause between alias/class and GET/LIST.
$whereIndex = -1
for ($i = 0; $i -lt $sourceTokens.Count; $i++) {
    if ($sourceTokens[$i] -ieq 'where') { $whereIndex = $i; break }
}
$whereClause = $null
if ($whereIndex -ge 0) {
    $whereParts = @()
    for ($i = $whereIndex + 1; $i -lt $sourceTokens.Count; $i++) { $whereParts += $sourceTokens[$i] }
    $whereClause = ($whereParts -join ' ').Trim()
    if ($whereClause.Length -ge 2) {
        if (($whereClause.StartsWith('"') -and $whereClause.EndsWith('"')) -or
            ($whereClause.StartsWith("'") -and $whereClause.EndsWith("'"))) {
            $whereClause = $whereClause.Substring(1, $whereClause.Length - 2)
        }
    }
    if ([string]::IsNullOrWhiteSpace($whereClause)) { Write-ShimError 'WHERE clause is empty.' }
}

# Determine requested properties.
$propertyTokens = @()
for ($i = $verbIndex + 1; $i -lt $tokens.Count; $i++) { $propertyTokens += $tokens[$i] }
$propertyText = ($propertyTokens -join ' ').Trim()
$properties = @()

if ($verb -eq 'list') {
    $adverb = if ($propertyTokens.Count -gt 0) { $propertyTokens[0].ToLowerInvariant() } else { 'full' }
    if ($adverb -eq 'brief') {
        if (-not $briefProperties.ContainsKey($className)) {
            Write-ShimError ("LIST BRIEF is not defined for {0}; use GET with explicit properties." -f $className)
        }
        $properties = @($briefProperties[$className])
    }
    elseif ($adverb -eq 'full') {
        $useAll = $true
    }
    else {
        Write-ShimError ("LIST mode '{0}' is not supported; use LIST BRIEF/FULL or GET." -f $adverb)
    }
}
elseif ($useAll) {
    $properties = @()
}
elseif (-not [string]::IsNullOrWhiteSpace($propertyText)) {
    $properties = @($propertyText -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ })
}
else {
    Write-ShimError 'no properties were specified. Use GET Property[,Property...] or GET /ALL.'
}

try {
    if ($whereClause) {
        $items = @(Get-CimInstance -ClassName $className -Filter $whereClause -ErrorAction Stop)
    }
    else {
        $items = @(Get-CimInstance -ClassName $className -ErrorAction Stop)
    }
} catch {
    Write-ShimError ("WMI query failed for {0}: {1}" -f $className, $_.Exception.Message) 1
}

# If /ALL or LIST FULL was requested, derive the class property list from the
# first returned object, or query class metadata when no instances exist.
if ($useAll) {
    if ($items.Count -gt 0) {
        $properties = @($items[0].CimClass.CimClassProperties | ForEach-Object { $_.Name })
    }
    else {
        try {
            $classInfo = Get-CimClass -ClassName $className -ErrorAction Stop
            $properties = @($classInfo.CimClassProperties | ForEach-Object { $_.Name })
        } catch {
            Write-ShimError ("could not read metadata for {0}: {1}" -f $className, $_.Exception.Message) 1
        }
    }
}

# Validate property names against WMI class metadata.
try {
    $classInfo = Get-CimClass -ClassName $className -ErrorAction Stop
    $knownProperties = @($classInfo.CimClassProperties | ForEach-Object { $_.Name })
} catch {
    $knownProperties = @()
}
foreach ($property in $properties) {
    if ($knownProperties.Count -gt 0 -and $knownProperties -notcontains $property) {
        Write-ShimError ("property '{0}' does not exist on {1}." -f $property, $className)
    }
}

# Materialize rows in the exact requested property order.
$rows = @()
foreach ($item in $items) {
    $row = @()
    foreach ($property in $properties) {
        $value = $item.$property
        $row += (ConvertTo-WmicText $value)
    }
    $rows += ,$row
}

if ($useValue) {
    foreach ($row in $rows) {
        for ($i = 0; $i -lt $properties.Count; $i++) {
            [Console]::Out.WriteLine(($properties[$i] + '=' + [string]$row[$i]))
        }
        [Console]::Out.WriteLine('')
    }
}
elseif ($format -eq 'csv') {
    $header = @('Node') + $properties
    [Console]::Out.WriteLine((($header | ForEach-Object { Escape-CsvField ([string]$_) }) -join ','))
    foreach ($row in $rows) {
        $csvRow = @($env:COMPUTERNAME)
        $csvRow += $row
        [Console]::Out.WriteLine((($csvRow | ForEach-Object { Escape-CsvField ([string]$_) }) -join ','))
    }
}
else {
    Write-TableOutput -Properties $properties -Rows $rows
}

exit 0
