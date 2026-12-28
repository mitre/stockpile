# Caldera Plugin: Stockpile

## Overview:

The Stockpile plugin supplies Caldera with TTPs and adversary profiles. This plugin serves as the core repository of abilities, adversaries, planners and facts. These components are all loaded through the `plugins/stockpile/data/*` directory.

[Read the full docs](https://caldera.readthedocs.io/en/latest/Plugin-library.html#stockpile)

## Installation:

Caldera enables the plugin by default. It is in the `plugins` list of `conf/local.yml`, or of `conf/default.yml` if you start the server with `--insecure`.

## Dependencies/Requirements:

The plugin loads with a standard Caldera installation. These parts need more:

- `.donut` payloads: the `donut-shellcode` package from `requirements.txt`, on a server with an x86-64 processor, and a Sandcat agent with the `donut` extension.
- The `steganography` obfuscator: the `requests` package from `requirements.txt`, and a server that can reach `aws.random.cat`, where it asks for a picture. On a server with an ARM processor, such as a Mac with the M chip series, install `requests` by itself.
- The C# code of System processes (its `.donut` payload) and of Find LSASS Process ID: the Builder plugin with Docker, which compiles it. Add `builder` to the `plugins` list to enable it. The PowerShell command of both abilities runs with a standard installation.
- File Hunter Mission and Inject Sandcat DLL into process: GoLang on the server, which builds their programs. The DLL also needs the `mingw-w64` compiler.
- Abilities for a Sandcat agent with an extension, which a server with GoLang builds: `shellcode` for Spawn calculator (shellcode) and Shutdown Target System, `shells` for Quit Outlook and Stop PowerShell processes, `native_aws` for Exfil Compressed Archive to S3 via Golang. For `native_aws`, add the Go module `github.com/aws/aws-sdk-go` to Sandcat's `gocat/go.mod` before Caldera starts.
- The ADCS abilities: the tools that the [AD CS guide](docs/adcs-esc.md) lists.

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
