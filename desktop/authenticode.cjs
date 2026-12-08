const { execFileSync } = require("node:child_process");
const path = require("node:path");

function signedPublisher(file) {
  if (process.platform !== "win32" || !file || !process.env.SystemRoot) return null;
  const powershell = path.win32.join(
    process.env.SystemRoot,
    "System32/WindowsPowerShell/v1.0/powershell.exe",
  );
  try {
    return (
      execFileSync(
        powershell,
        [
          "-NoProfile",
          "-NonInteractive",
          "-Command",
          "$ErrorActionPreference = 'Stop'; " +
            "Import-Module (Join-Path $PSHOME 'Modules/Microsoft.PowerShell.Security/Microsoft.PowerShell.Security.psd1'); " +
            "$OutputEncoding = [Console]::OutputEncoding = [Text.UTF8Encoding]::new(); " +
            "$s = Get-AuthenticodeSignature -LiteralPath $env:MATCH_HISTORY_SIGNATURE_FILE; " +
            "if ($s.Status -eq 'Valid' -and $s.SignatureType -eq 'Authenticode' " +
            "-and $null -ne $s.TimeStamperCertificate) { $s.SignerCertificate.Subject }",
        ],
        {
          encoding: "utf8",
          env: { ...process.env, MATCH_HISTORY_SIGNATURE_FILE: file },
          timeout: 20000,
          windowsHide: true,
          stdio: ["ignore", "pipe", "pipe"],
        },
      ).trim() || null
    );
  } catch {
    return null;
  }
}

function authenticatedUpdater(NsisUpdater, publisher, identify = signedPublisher) {
  if (!publisher) return null;
  function matches(file) {
    return Boolean(file) && identify(file) === publisher;
  }
  const rejection = "The update installer does not have a valid Match History publisher signature.";
  class AuthenticatedUpdater extends NsisUpdater {
    constructor() {
      super();
      this.disableWebInstaller = true;
      this.verifyUpdateCodeSignature = async (_names, file) => (matches(file) ? null : rejection);
    }

    isVerifiedInstaller() {
      return matches(this.installerPath);
    }

    doInstall(options) {
      // Cached updates can bypass the download verifier. Check again at launch,
      // including when electron-updater installs automatically on quit.
      if (!this.isVerifiedInstaller()) throw new Error(rejection);
      return super.doInstall(options);
    }
  }
  return new AuthenticatedUpdater();
}

module.exports = { authenticatedUpdater, signedPublisher };
