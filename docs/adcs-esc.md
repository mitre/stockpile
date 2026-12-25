# AD CS ESC1-4 adversary emulation

This guide covers the AD CS certificate-abuse abilities and profiles: what they
do, how they branch, the tools they need, how to stage and run them, and the
safety considerations. The abilities are OS-agnostic: the same profile runs on a
Linux or a Windows agent, a shared parser normalizes the output, and the fact
contract is identical across platforms. Caldera selects the right executor per
agent OS.

The plugin enumerates vulnerable certificate templates, branches into the
correct exploitation path from the discovered facts, and recovers the domain
administrator NT hash via PKINIT UnPAC-the-Hash. The recovered hash is emitted as
stockpile-native facts (`domain.user.name`, `domain.user.ntlm`) for chaining into
existing lateral-movement abilities.

Validated end to end against a live lab with certipy v5.1.0, Certify v1.1.0,
Rubeus v2.2.0, on Caldera/stockpile 5.3.0.

| Role | Platform | Status |
| --- | --- | --- |
| Agent | Ubuntu 24.04 | all branches |
| Agent | Windows 10 | all branches |
| Agent | Windows 11 | all branches |
| Infrastructure (DC) | Windows Server 2022 | target of all AD/Kerberos operations |
| Infrastructure (CA) | Windows Server 2022 | issued certificates across all branches |
| Agent | Windows Server (any) | not yet validated |

> These abilities enroll certificates as the domain administrator and recover
> credential material. Run them only against a domain, CA, and templates you own
> and are authorized to test.

## Guardrails

- Lab use only. Run exclusively against AD infrastructure you own and are
  authorized to test.
- ESC4 modifies AD state. It rewrites a certificate template, then restores it in
  cleanup. Snapshot the DC before running ESC4 and confirm the restore before
  moving on. See the ESC4 section.

## What is covered

| ESC | Abuse | Request ability |
| --- | --- | --- |
| ESC1 | Enrollee-supplied SAN + client-auth EKU, request a cert as administrator | `ADCS ESC1: Request Certificate as Administrator` |
| ESC2 | Any Purpose (or no) EKU, two-step enrollment-agent chain | `ADCS ESC2: Any-Purpose Certificate On-Behalf-Of Administrator` |
| ESC3 | Certificate Request Agent EKU, two-step enrollment-agent chain | `ADCS ESC3: Enrollment Agent On-Behalf-Of Administrator` |
| ESC4 | Dangerous write permissions over the template object | `ADCS ESC4: Reconfigure Vulnerable Template then Enroll` |

All four feed the shared `ADCS: Authenticate with Certificate (UnPAC-the-Hash)`
ability, which uses the issued certificate to recover the target NT hash.

Profiles:

- `ADCS ESC1 to Domain Admin` (headline single-branch demo)
- `ADCS ESC2 to Domain Admin`
- `ADCS ESC3 to Domain Admin`
- `ADCS ESC4 to Domain Admin` (modifies AD, see the ESC4 section)
- `ADCS Multi-ESC Sweep (ESC1-3)` (breadth demo, read-only branches only)

## Architecture: fact-driven branching

The enumerate ability runs `certipy find -vulnerable -json` (Linux) or
`Certify.exe find /vulnerable` (Windows), and the `esc_find` parser emits per-ESC
typed facts, each template linked to the CA that issued it:

```
esc1.template.name  --issued_by-->  esc1.ca.name
esc2.template.name  --issued_by-->  esc2.ca.name
esc3.template.name  --issued_by-->  esc3.ca.name
esc4.template.name  --issued_by-->  esc4.ca.name
```

Each request ability references only its own ESC facts, so an ability whose fact
variables are never filled simply does not run. The planner fires only the
branches for ESC classes that were actually found, with no conditional logic.

A successful request ability echoes the written `.pfx` path, captured by
`esc_pfx` into a platform-scoped fact (`esc.cert.pfx.linux` on Linux,
`esc.cert.pfx.windows` on Windows). The shared auth ability runs once per pfx
fact, so every branch feeds the same UnPAC-the-Hash step. The platform scoping is
what lets a single operation target Linux and Windows agents at once without a
Linux pfx path being handed to a Windows agent (see "Running both platforms").

### ESC2 / ESC3 dual-flag

certipy flags an Any Purpose EKU template as both ESC2 and ESC3, since an Any
Purpose cert is enrollment-agent capable. So `esc3.template.name` may hold
multiple values and the planner fires one ESC3 link per value. This is correct:
the output filename embeds the template name, so links never overwrite each
other. The single-branch ESC2 and ESC3 profiles omit the other branch's ability
to keep each a clean test.

## Tools you need to supply

These abilities call external offensive tools. They are NOT shipped with
stockpile, by design. You supply them yourself: stage the Windows binaries as
payloads, and install certipy on the Linux agent.

| Platform | Tool | Tested version | Used by |
| --- | --- | --- | --- |
| Windows | `Certify.exe` | v1.1.0 | enumerate, ESC1-4 request |
| Windows | `Rubeus.exe` | v2.2.0 | auth (UnPAC-the-hash) |
| Linux | `certipy` | v5.1.0 | every ability |

The ability descriptions name the tool each one needs, and the Caldera server
warns at load time that `Certify.exe` and `Rubeus.exe` are missing from the
payload directory. That warning is expected: stage the payloads (below) and it
clears.

### Windows binaries and hashes

You do NOT need to compile anything. The Windows abilities run the GhostPack
binaries as a child process via `Process.Start` (see below), so a stock
precompiled x86 binary works as-is. These are the community-compiled x86 builds
the abilities were validated against.

| Binary | Version | SHA256 | Size | Source |
| --- | --- | --- | --- | --- |
| `Certify.exe` | v1.1.0 | `af5c3a5f68323ac68b258dae37c20e48f594118d08479f92a78bd54d26debd9a` | 174080 bytes | depradip/Ghostpack_CompiledBinaries |
| `Rubeus.exe` | v2.2.0 | `1bfbefa4ff4d0df3ee0090b5079cf84ed2e8d5377ba5b7a30afd88367d57b9ff` | 446976 bytes | depradip/Ghostpack_CompiledBinaries |

These are community-compiled x86 binaries, not official GhostPack releases.
Verify the hashes before using them anywhere outside your own lab:

```
# Windows
Get-FileHash .\Certify.exe -Algorithm SHA256
Get-FileHash .\Rubeus.exe  -Algorithm SHA256

# Linux
sha256sum Certify.exe Rubeus.exe
```

If you would rather build your own, Certify from the GhostPack source (the last
v1.x before the 2.0 rewrite) and Rubeus from master both work, built as Release
in Visual Studio. Because execution is via `Process.Start`, the build
architecture (x86 or AnyCPU) does not matter. Your own build will not match the
hashes above, so record its own.

### Why Process.Start instead of Assembly.Load

The Windows abilities launch the binary as a child process with stdout captured,
rather than reflectively loading it in memory. Two problems with in-memory
loading, both found during validation on Win10 and Win11, drove this:

- `Assembly.Load(byte[])` throws `BadImageFormatException` on 64-bit Windows for
  an x86 assembly, and the common precompiled GhostPack binaries are x86.
- `Assembly.LoadFrom(path)` cannot resolve Certify's COM interop dependency
  (`Interop.CERTENROLLLib`, used by the `request` command) when the assembly is
  loaded from a temp directory.

`Process.Start` has neither problem: the OS resolves COM interop and architecture
matching natively, the same way running the binary from a command prompt does.
Caldera delivers the binary as a payload; the executor reads the bytes, deletes
the delivered file immediately, writes the bytes to a random temp path, runs it
as a child process with `RedirectStandardOutput`/`RedirectStandardError`, and
deletes the temp binary when the process exits. The binary therefore exists on
disk at a random temp path only for the 1-3 seconds the child runs.

Certify emits a PEM (PKCS#1 key plus certificate); the parent converts it to an
empty-password PFX in-process via manual DER parsing into `RSAParameters`,
because .NET Framework 4.8 (the sandcat runtime) lacks `ImportFromPem`.

## Staging the tools

### Windows payloads

```
plugins/stockpile/data/payloads/Certify.exe
plugins/stockpile/data/payloads/Rubeus.exe
```

### Linux

```
pipx install certipy-ad==5.1.0
```

## Running on Windows

Two agent-side requirements, both found during validation, or the operation
fails before it starts:

- **Launch sandcat with a writable `-WorkingDirectory`.** The executors locate
  the delivered payload with `[IO.Directory]::GetCurrentDirectory()`. If sandcat
  inherits `C:\Windows\System32` as its CWD (the default when started from an
  elevated Start-menu PowerShell on Win11), payload delivery fails.

  ```powershell
  Start-Process -FilePath C:\Users\Public\sandcat.exe `
    -ArgumentList "-server http://<caldera>:8888 -group red" `
    -WorkingDirectory "C:\Users\Public" `
    -WindowStyle hidden
  ```

- **Add Defender exclusions for the payload path.** Defender recognizes Certify
  and Rubeus by signature and quarantines them on delivery, before the executor
  can read them. Add exclusions (as Administrator) that match your
  `-WorkingDirectory`:

  ```powershell
  Add-MpPreference -ExclusionPath "C:\Users\Public"
  Add-MpPreference -ExclusionProcess "sandcat.exe"
  ```

  Remove the exclusions once the operation is done, so the agent is not left
  with a permanent gap in coverage:

  ```powershell
  Remove-MpPreference -ExclusionPath "C:\Users\Public"
  Remove-MpPreference -ExclusionProcess "sandcat.exe"
  ```

### Windows implementation notes (PS 5.1)

The Windows executors target Windows PowerShell 5.1, the sandcat runtime. A few
constraints found during validation:

- `$pwd.Path` diverges from the process CWD on Win11: elevated or system-context
  processes initialize `$pwd` to `C:\WINDOWS\system32`. The executors use
  `[IO.Directory]::GetCurrentDirectory()`, stored in `$cwd` at the top of the
  command (a bare method call as a cmdlet argument fails to parse in PS 5.1), to
  get the real working directory where sandcat delivers payloads.
- Caldera 5.3.0 atomic-planner regex (`re_limited = r'#{.*\[*\]}'`) is greedy: if
  any `#{fact}` appears before a `]}` later in the command (including inside a
  scriptblock), the planner throws `AttributeError: 'NoneType' ... group` and
  fires zero decisions. The executors avoid `]}` after a fact variable, using
  `|Select-Object -First 1` instead of a trailing `[0]` index.
- Multi-valued fact cleanup: Caldera cleanup commands receive a single fact
  substitution and do not iterate multi-valued facts, so the ESC2/ESC3 Windows
  cleanup removes files with a wildcard (`adcs_esc*_*_win.pfx`) regardless of
  which template name the planner bound.

## Running on Linux

The Linux executors run certipy from the agent host and reach the CA over the
network, so no offensive tool runs on the victim endpoint. Requirements:

- certipy installed on the agent host
- network reachability to the DC (LDAP) and CA (RPC/445)
- low-privilege domain credentials seeded in the fact source

### Credential handling on Linux

On Linux the domain password is passed on the certipy command line
(`-p '#{esc.domain.password}'`) for the enumerate and ESC1-4 request abilities. So
the password is written into the operation command and stored with the operation
(visible in the operation report and the fact source). This is how certipy takes
credentials, not an oversight, so treat operation output accordingly in a shared
or recorded environment. The Windows abilities and the Linux auth step do not put
a password on the command line; auth uses the issued `.pfx`.

## Running both platforms in one operation

The issued certificate is captured into a platform-scoped fact,
`esc.cert.pfx.linux` on Linux and `esc.cert.pfx.windows` on Windows, and the auth
ability's two executors each consume only their own. So an operation can target a
Linux group and a Windows group at once without a Linux pfx path being handed to
a Windows agent, or the reverse. Single-platform operations are unaffected.

## Setting up the operation facts

Copy `data/sources/adcs_esc_source.yml.example` to a real source and fill in your
lab values.

| Fact | Description |
| --- | --- |
| `esc.domain.fqdn` | Domain FQDN (e.g. `lab.local`) |
| `esc.domain.netbios` | NetBIOS domain name |
| `esc.domain.dc_ip` | Domain controller IP |
| `esc.ca.host` | CA hostname (DNS or NetBIOS name, never an IP) |
| `esc.ca.ip` | CA IP address |
| `esc.domain.user` | Low-privilege user |
| `esc.domain.password` | Low-privilege password |
| `esc.target.template` | Client-auth template for the ESC2/ESC3 on-behalf-of step (default `User`) |

`esc.ca.host` must be the CA's DNS or NetBIOS name, not its IP: certipy uses it as
the SMB/NetBIOS remote name and an IP produces a NetBIOS timeout. `esc.ca.ip` is
passed separately as `-target-ip` to skip DNS resolution. `esc.target.template`
is an ordinary client-auth template the admin cert is issued through for the
on-behalf-of step, NOT the vulnerable template; certipy validates on-behalf-of
targets against schema v1 templates, and stock `User` is schema v1.

## How templates pair with CAs

Each request ability carries a `basic` requirement on the `issued_by`
relationship, so a template is only ever attempted against its own CA:

```
requirements:
  - plugins.stockpile.app.requirements.basic:
    - source: esc1.template.name
      edge: issued_by
      target: esc1.ca.name
```

Without this requirement Caldera would cross-join every template against every CA
it found. The enumerate parser already stores the link, so the requirement just
consumes it.

## ESC4 safety

The ESC4 ability MODIFIES AD STATE. It backs up the target template, rewrites it
into an ESC1-vulnerable configuration, enrolls a certificate as administrator,
then restores the original configuration in cleanup. On Windows the rewrite uses
`[ADSI]` (`System.DirectoryServices.DirectoryEntry`, pure .NET, no external
tool); on Linux it uses certipy. Four attributes are rewritten and restored:

| Attribute | Rewrite value | Restored to |
| --- | --- | --- |
| `msPKI-Certificate-Name-Flag` | 1 (ENROLLEE_SUPPLIES_SUBJECT) | original |
| `pKIExtendedKeyUsage` | Client Auth OID only | original EKU set |
| `msPKI-Certificate-Application-Policy` | Client Auth OID only | original |
| `msPKI-Enrollment-Flag` | 0 | original |

The `nTSecurityDescriptor` (ACL) is intentionally not modified: the
assumed-breach user already holds enrollment rights via the Full Control / All
Extended Rights grant that constitutes the ESC4 condition. The backup is written
before any AD write (`$env:TEMP` on Windows, `/tmp` on Linux).

Procedure:

1. Snapshot the DC before running.
2. Capture a baseline of the template configuration.
3. Run the ESC4 profile with Auto Close enabled and let it finish; cleanup only
   fires on a clean close, so do not stop it by hand.
4. Verify the restore against the baseline.
5. If cleanup does not run (agent death, manual stop), the template stays
   ESC1-vulnerable (open to any authenticated user) until you restore it by hand
   from the retained backup file.

For this reason ESC4 is deliberately excluded from the `ADCS Multi-ESC Sweep`
profile. Run it only from the dedicated `ADCS ESC4 to Domain Admin` profile.

## Detection notes

Key telemetry this plugin generates, for detection engineering. Example
identifiers below are placeholders.

- **CA issuance (Event ID 4886 request / 4887 issuance).** The subject/SAN
  mismatch is the primary signal: the subject is the low-privilege requester
  (e.g. `CORP\lowprivuser`) while the SAN or UPN names the privileged target.
  `RequestId` correlates the 4886/4887 pair and maps to the CA database entry
  (`certutil -view -restrict "RequestID=<id>"`) for the full SAN. A template name
  is normally absent from these events; retrieve it from the CA database by
  `RequestId` if needed.
- **PKINIT authentication (DC Event ID 4768).** `PreAuthType = 16` with the
  Certificate Information fields (`CertIssuerName`, `CertSerialNumber`,
  `CertThumbprint`) populated, where `TargetUserName` is a privileged account but
  `IpAddress` belongs to a low-privilege workstation. UnPAC-the-hash defaults to
  `TicketEncryptionType 0x17` (RC4-HMAC), which may differ in hardened
  environments.
- **ESC4 template modification.** A directory-service change on the template
  object, a certificate request, then a second change (the restore). The
  rewrite/restore pair is a distinct pattern.
- **Enrollment-agent requests (ESC2/ESC3).** On-behalf-of requests (CMC with a
  signer certificate) in the CA audit log.

## Extending

To add a new ESC class:

1. Add the ESC key to `esc_find.SUPPORTED` and implement detection in the Certify
   text branch if the class has a distinct template characteristic.
2. Create a request ability referencing `#{escN.template.name}` and
   `#{escN.ca.name}`, with the matching `issued_by` requirement, and emit the pfx
   into `esc.cert.pfx.linux` / `esc.cert.pfx.windows`.
3. Add the new ability to the relevant adversary profiles.

The auth ability is shared and services any branch that produces a pfx fact, so
no change is needed there.

## Attribution

Techniques: Certified Pre-Owned (Will Schroeder and Lee Christensen, SpecterOps).
certipy by Oliver Lyak (ly4k). Certify and Rubeus by GhostPack. Plugin by Will
Swanda (0xWr417h).
