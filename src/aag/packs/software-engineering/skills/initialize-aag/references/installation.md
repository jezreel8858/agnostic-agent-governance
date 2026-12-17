# Bootstrap with no checkout or MCP

## Windows standalone

Before checking PATH, use the installation location approved by the operator.
The suggested directory is `%LOCALAPPDATA%\Programs\AAG`. If needed, read
only `InstallLocation` under
`HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\AAGStandalone_is1`.
Treat the registry and local files as hints. Resolve ambiguity with the
operator before executing anything. Never use a launcher from a project.

Invoke the approved absolute `HOME\bin\aag.exe` with `distribution`. Confirm
`installation.manager` is `standalone`, the stable `executable` matches and
the private `interpreter` belongs to the active version under this home.
Use that same executable for onboarding and MCP. Pass `--home HOME` and check
the effective configuration and runtime. Do not use a versioned Python path,
install Python, run pip, suggest uv, create environments or replace the active
version. Continue with workspace and host setup. If a standalone installation
needs repair or upgrade, stop and direct the operator to approved Windows
setup. Keep previous installations separate.

## Other channels

Use an approved local terminal outside checkouts. Identify the IDE terminal
and available shell. Check command locations without executing untrusted files
(`Get-Command` in PowerShell, `where.exe` in CMD or `command -v` in Bash).
Prefer absolute paths from the operator's installation or approved tool
catalog. Check AAG, Python, uv, pipx, an existing venv and, if needed, Git.
Look for a known managed home with `entry/Scripts/aag.exe` or `entry/bin/aag`.
Do not search entire drives or run tools from the project. Ask for the
approved location when needed. A missing PATH entry alone needs no reinstall.

Run executables with separate arguments, without a shell where possible.
For PowerShell 5.1 or 7 use `& $exe @arguments` and check `$LASTEXITCODE`.
In CMD quote each path, check `errorlevel` and avoid interpolating shell
syntax. In Bash use `"$exe" "${arguments[@]}"` and check the exit status.
For native Windows tools in Git Bash use drive paths such as `D:/Tools A/`
or `cygpath -m` on individual paths. Keep spaces and Unicode intact.

Use approved Python 3.12 or 3.13 for the tested matrix. Check the absolute
interpreter without AAG or third-party imports using these arguments

~~~text
-I -B -c "import sys,platform; print(sys.executable,sys.version,sys.platform,platform.machine())"
~~~

Choose a private writable home and temporary directory outside projects, on
another approved volume if needed. Check the first set of `RUNNER_TEMP`,
`TMPDIR`, `TEMP`, `TMP` for the Windows kit. Adjust only the authorized child
environment. Leave PATH, machine policies and permissions unchanged. If Python,
Git or another prerequisite is missing, get separate permission before any install.

Prefer an existing working AAG. Confirm the intended version, source, manager,
MCP support and presence of onboarding. The original 0.2.0 lacks onboarding.
Use a compatible version approved for this environment. Show the exact source,
version, profile, target and changes before requesting installation authority.
Never execute the skill ZIP as an installer.

* **Approved offline kit**. Use the Windows x64 kit for this CPython minor
  and profile. Protect the file against replacement. Check its SHA-256 against
  a trusted independent digest **before** running it, for example with
  `Get-FileHash -Algorithm SHA256 -LiteralPath $kit`. Stop on any mismatch.
  Invoke the approved Python with `-I -B KIT.zip --home HOME` using absolute
  paths. For a requested managed upgrade, stop users of the installation,
  verify the new same-profile kit and add `--upgrade`. Keep the previous version.
* **Approved index**. Prefer the existing installation manager. Check that
  configured indexes and extra sources are all authorized. Keep credentials
  outside arguments and reports. With approval for a new isolated installation,
  invoke Python with `-I -m venv VENV` in a fresh private directory. Use its
  `Scripts/python.exe` or `bin/python` with `-I -m pip install --only-binary=:all:
  "agnostic-agent-governance[mcp]==VERSION"`. Replace VERSION with the approved
  exact release. Omit `[mcp]` for local-only use. The adjacent `aag.exe` or
  `aag` works without activation. For a preconfigured uv use
  `--no-python-downloads tool install --python PYTHON SPEC` with the same pin.
  For pipx use `install --backend pip --fetch-python never --python PYTHON SPEC`
  only where supported. Check manager help and preserve its configured paths.
  For an authorized change to an existing environment use its own supported
  upgrade procedure. Avoid forced installation and system Python changes.

Recheck the absolute entry point with `--version`, `distribution` and
`onboard --help` before continuing. An internal provenance label alone cannot
authenticate the downloaded package.
