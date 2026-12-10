# Exchange Online part of graph.sh: shared mailboxes (<alias>-noreply sender, <alias>-capture
# dev capture) + RBAC for Applications scoped to them.
# Run by graph.sh with: pwsh -NoProfile -File graph.ps1 -AppId .. -SpObjectId .. -Domain ..
# A new tenant may still be upgrading, which blocks Enable-OrganizationCustomization and
# management scopes. Then the script keeps its one signed-in session and retries every
# -WaitMinutes (default 30) for up to -MaxHours (default 24). Exit codes: 0 done,
# 2 gave up waiting, 3 the session expired (re-run for a new sign-in code).
param(
  [string]$AppId, [string]$SpObjectId, [string]$Domain,
  [string]$Alias, [string]$DisplayName,
  [int]$WaitMinutes = 30, [int]$MaxHours = 24,
  # Optional custom mail domain (verified in Entra). Its DNS zone lives in Cloud DNS:
  [string]$CustomDomain = "", [string]$DnsProject = "", [string]$DnsZone = ""
)
$ErrorActionPreference = "Stop"
Import-Module ExchangeOnlineManagement
Connect-ExchangeOnline -Device -ShowBanner:$false

$mailboxes = @("$Alias-noreply", "$Alias-capture")
foreach ($box in $mailboxes) {
  if (-not (Get-Mailbox -Identity "$box@$Domain" -ErrorAction SilentlyContinue)) {
    New-Mailbox -Shared -Name $box -Alias $box -PrimarySmtpAddress "$box@$Domain" | Out-Null
    Write-Host "Shared mailbox created: $box@$Domain"
  }
  # The scope below selects mailboxes by this attribute: only these two.
  Set-Mailbox -Identity "$box@$Domain" -CustomAttribute1 "$Alias-app"
}

if ($CustomDomain) {
  # Exchange adds a verified domain as an accepted domain a few minutes after verification.
  for ($i = 0; -not (Get-AcceptedDomain -Identity $CustomDomain -ErrorAction SilentlyContinue); $i++) {
    if ($i -ge 30) { throw "Accepted domain $CustomDomain did not appear in Exchange." }
    Write-Host ("{0:HH:mm} waiting for accepted domain {1}" -f (Get-Date), $CustomDomain)
    Start-Sleep -Seconds 60
  }
  $newNames = @{ "$Alias-noreply" = "noreply"; "$Alias-capture" = "capture" }
  foreach ($box in $newNames.Keys) {
    $address = "$($newNames[$box])@$CustomDomain"
    # The accepted domain is listed before every Exchange server can use it: retry.
    for ($i = 0; ; $i++) {
      try {
        Set-Mailbox -Identity "$box@$Domain" -WindowsEmailAddress $address -ErrorAction Stop
        break
      } catch {
        if ($i -ge 45 -or $_.Exception.Message -notmatch "accepted domain") { throw }
        Write-Host ("{0:HH:mm} domain not usable yet for {1}; retrying in 1 min" -f (Get-Date), $box)
        Start-Sleep -Seconds 60
      }
    }
    Write-Host "Primary address of $box is now $address"
  }
  # DKIM knows the domain some minutes after the mailboxes do; until then it only
  # warns "couldn't be found", so wait for a config that carries both selector targets.
  for ($i = 0; ; $i++) {
    $dkim = Get-DkimSigningConfig -Identity $CustomDomain -ErrorAction SilentlyContinue
    if ($dkim -and $dkim.Selector1CNAME -and $dkim.Selector2CNAME) { break }
    if (-not $dkim) {
      try { New-DkimSigningConfig -DomainName $CustomDomain -Enabled $false -ErrorAction Stop | Out-Null }
      catch { Write-Host ("{0:HH:mm} DKIM not available yet: {1}" -f (Get-Date), $_.Exception.Message) }
    }
    if ($i -ge 60) { throw "DKIM configuration for $CustomDomain has no selector targets." }
    Start-Sleep -Seconds 60
  }
  foreach ($sel in @(@("selector1", $dkim.Selector1CNAME), @("selector2", $dkim.Selector2CNAME))) {
    if (-not $sel[1]) { throw "Empty DKIM target for $($sel[0]): no DNS record written." }
    $name = "$($sel[0])._domainkey.$CustomDomain."
    $exists = & gcloud dns record-sets list --zone=$DnsZone --project=$DnsProject `
      --filter="name=$name AND type=CNAME" --format="value(name)" 2>$null
    if (-not $exists) {
      & gcloud dns record-sets create $name --zone=$DnsZone --project=$DnsProject `
        --type=CNAME --ttl=300 --rrdatas="$($sel[1])." | Out-Null
      Write-Host "DKIM CNAME created: $name -> $($sel[1])"
    }
  }
}

function Apply-Scope {
  # DKIM is switched on here so it is retried with the rest (DNS may still be propagating).
  if ($CustomDomain -and -not (Get-DkimSigningConfig -Identity $CustomDomain).Enabled) {
    Set-DkimSigningConfig -Identity $CustomDomain -Enabled $true
    Write-Host "DKIM enabled for $CustomDomain."
  }
  # A new tenant is "dehydrated": custom management scopes need this once.
  if ((Get-OrganizationConfig).IsDehydrated) {
    Enable-OrganizationCustomization
    Write-Host "Organization customization enabled."
  }
  if (-not (Get-ServicePrincipal -Identity $AppId -ErrorAction SilentlyContinue)) {
    New-ServicePrincipal -AppId $AppId -ObjectId $SpObjectId -DisplayName $DisplayName | Out-Null
  }
  if (-not (Get-ManagementScope -Identity "$Alias mailboxes" -ErrorAction SilentlyContinue)) {
    New-ManagementScope -Name "$Alias mailboxes" `
      -RecipientRestrictionFilter "CustomAttribute1 -eq '$Alias-app'" | Out-Null
  }
  foreach ($role in @("Application Mail.Send", "Application Mail.ReadWrite")) {
    $name = "$Alias $role"
    if (-not (Get-ManagementRoleAssignment -Identity $name -ErrorAction SilentlyContinue)) {
      New-ManagementRoleAssignment -Name $name -App $AppId -Role $role `
        -CustomResourceScope "$Alias mailboxes" | Out-Null
    }
  }
}

$deadline = (Get-Date).AddHours($MaxHours)
while ($true) {
  try {
    Apply-Scope
    break
  } catch {
    $msg = $_.Exception.Message
    if ($msg -match "401|Unauthorized|token.*expired|AADSTS|re-?authenticate|Connect-ExchangeOnline") {
      Write-Host "SESSION EXPIRED: $msg"
      exit 3
    }
    if ($msg -notmatch "being upgraded|isn't currently allowed|Enable-OrganizationCustomization|try again|CNAME|DNS") {
      throw
    }
    if ((Get-Date) -ge $deadline) { Write-Host "GAVE UP after $MaxHours h: $msg"; exit 2 }
    Write-Host ("{0:HH:mm} not ready yet ({1}); retrying in {2} min" -f (Get-Date),
      ($msg -replace '\s+', ' ').Trim().Substring(0, [Math]::Min(90, $msg.Length)), $WaitMinutes)
    Start-Sleep -Seconds ($WaitMinutes * 60)
  }
}

$ok = $true
foreach ($box in $mailboxes) {
  $r = Test-ServicePrincipalAuthorization -Identity $AppId -Resource "$box@$Domain" |
    Where-Object { $_.RoleName -like "Application Mail.*" }
  Write-Host ("Access check {0}: {1}" -f $box, (($r | ForEach-Object { "$($_.RoleName)=$($_.InScope)" }) -join ", "))
  if (@($r | Where-Object { $_.InScope }).Count -lt 2) { $ok = $false }
}
Disconnect-ExchangeOnline -Confirm:$false
if (-not $ok) { Write-Host "SCOPE NOT CONFIRMED: tenant-wide grant kept."; exit 4 }
Write-Host "SCOPE CONFIRMED."
