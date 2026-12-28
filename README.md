# Caldera Plugin: Stockpile

## Overview:

The Stockpile plugin supplies Caldera with TTPs and adversary profiles. This plugin serves as the core repository of abilities, adversaries, planners and facts. These components are all loaded through the `plugins/stockpile/data/*` directory.

### Context:
Repository for abilities, adversaries, and facts

### Known Limitations:

- The `donut-shellcode` python package is not currently supported for ARM chip architectures. Thus the package cannot be installed on newer Mac systems with the M chip series.

## Installation:

This is a core Caldera plugin and is loaded by default via the plugin loader. Ensure it is present in the `plugins/` directory and listed as enabled in your active configuration file (`conf/local.yml`, or `conf/default.yml` if you start the server with `--insecure`).

## Dependencies/Requirements:

No additional dependencies are required beyond a standard Caldera installation, except for these:

- A `.donut` payload needs the `donut-shellcode` package that `requirements.txt` lists, and a Sandcat agent with the `donut` extension.
- The C# code of System processes (its `.donut` payload) and of Find LSASS Process ID needs the Builder plugin with Docker, which compiles it. Builder is not enabled by default. Both abilities also have a PowerShell command that needs none of this.
- The `steganography` obfuscator needs the `requests` package from the same file, and a server that can reach `aws.random.cat`, where it asks for a picture. Where `donut-shellcode` cannot be installed, pip installs nothing from that file; install `requests` by itself there.
- File Hunter Mission and Inject Sandcat DLL into process need Go on the server, which builds their programs. The DLL also needs the `mingw-w64` compiler.
- The ready-made Sandcat agents have no extensions and cannot run these abilities. A server with Go can build an agent with the extension: `shellcode` for Spawn calculator (shellcode) and Shutdown Target System, `shells` for Quit Outlook and Stop PowerShell processes, `native_aws` for Exfil Compressed Archive to S3 via Golang. For `native_aws`, the Go module `github.com/aws/aws-sdk-go` has to be in Sandcat's `gocat/go.mod` before Caldera starts.

## Getting Started:

For collection and exfiltration abilities added January 2022 (see list below), additional information for configuring these abilities can be found in the [examples](docs/Exfiltration-How-Tos.md) in the stockpile/docs/ folder.

*2022 Included abilities:*
- Advanced File Search and Stager
- Find Local Git Repositories & Compress Git Repository (tar)
- Compress staged directory (Password Protected)
- Compress Staged Directory (Password Protected) and Split Into Smaller Chunks
- Exfil Compressed Archive to FTP Server
- Exfil Compressed Archive to Dropbox
- Exfil Compressed Archive to Github Repository
- Exfil Compressed Archive to Github Gist
- Exfil Directory Files to GitHub (this exfiltrates files without archiving)
- Exfil Compressed Archive to S3 via AWS CLI
- Transfer Compressed Archive to Separate S3 Bucket via AWS CLI
- Scheduled Exfiltration
