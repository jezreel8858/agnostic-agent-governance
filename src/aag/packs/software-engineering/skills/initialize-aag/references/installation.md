# Bootstrap with no checkout or MCP

## Find the intended installation

Follow the terminal check in SKILL.md first. Use an approved location
outside checkouts, as the current user without elevation. Never change PATH.

1. Reuse the operator's trusted location or approved catalog. On Windows
   check the per-user standalone registration, including custom locations,
   before PATH. Read only `InstallLocation` under
   `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\AAGStandalone_is1`.
   If registry access is permitted, use the trusted absolute system
   `reg.exe` as REG_EXE, with the syntax for the selected shell below.
   The suggested location `%LOCALAPPDATA%\Programs\AAG` is only a hint.
2. Check approved managed homes (`entry/Scripts/aag.exe` or `entry/bin/aag`).
   Compare with all terminal launchers using `where.exe aag` in CMD or
   `type -aP aag` in Bash. Identify uv or pipx tools via approved manager
   receipts when available. Never scan drives or use a launcher from a project.
3. Resolve each candidate to an absolute file. Registration, PATH, MCP and
   local files are hints. With one trusted match reuse it. With standalone
   and uv or other ambiguous matches show the alternatives and ask which
   installation to use before execution. Preserve both. If discovery is
   inconclusive ask for the approved location or offer authorized installation.
4. Confirm trust in the build before invoking it. For unsigned Windows test
   builds verify the approved origin and Actions run, match `checks.json`
   `commit` to the job checkout (possibly a merge commit) and compare the
   installer EXE SHA-256 with `installer_sha256`. Use an allowed hash tool,
   e.g. `certutil.exe -hashfile "INSTALLER" SHA256` or `sha256sum -- "INSTALLER"`.
   Stop on mismatch. Report missing evidence as provenance `not_verified`.
   A checksum or version cannot establish trust. Respect the operator's policy.
5. Run the chosen absolute entry with `--version`, `distribution` and
   `onboard inspect --help`. Compare the effective executable, interpreter,
   installation manager and build. A syntax error calls for action-specific
   help and one corrected **read** before considering repair. Never replay
   uncertain effects or infer incompatibility from a version alone.

## Windows standalone

CMD registration lookup

~~~cmd
"%REG_EXE%" query "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\AAGStandalone_is1" /v InstallLocation
~~~

Git Bash registration lookup with MSYS argument conversion disabled for
this native call only

~~~bash
MSYS2_ARG_CONV_EXCL='*' "$REG_EXE" query 'HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\AAGStandalone_is1' /v InstallLocation
~~~

For the approved absolute `HOME\bin\aag.exe`, check `distribution`. Confirm
`installation.manager` is `standalone`, the stable `executable` matches and
the private `interpreter` belongs to the active version under this home.
Use that same executable for onboarding and MCP. Pass `--home HOME` and check
the effective configuration and runtime. Do not use a versioned Python path,
install Python, run pip, suggest uv, create environments or replace the active
version. Continue with workspace and host setup. If a standalone installation
needs repair or upgrade, stop and direct the operator to approved Windows
setup. Keep previous installations separate.

## Read-only syntax

Pass separate arguments when supported. For a JetBrains inspection after
selection use the following examples with trusted, nonempty process-local
variables. ENTRY is the absolute launcher. AAG_HOME is the approved home.
MCP_FILE is the editor-confirmed target. Omit its option if unknown.
SCOPE is the operator's choice, `project` or `user`. Project scope requires
explicit consent. Never change it to match an example or a personal MCP file.
Append the exact selection options. Global options precede `onboard`.
`--home` belongs **after** the action. Preserve spaces and Unicode.

In CMD disable delayed expansion and check `errorlevel`.

~~~cmd
"%ENTRY%" --workspace "%ANCHOR%" onboard inspect --host copilot-jetbrains --home "%AAG_HOME%" --executable "%ENTRY%" --scope "%SCOPE%" --profile "%PROFILE%" --window "%WINDOW%" --mcp-file "%MCP_FILE%"
~~~

In Git Bash use drive paths like `D:/Ferramentas Ação/AAG` or convert
individual paths via `cygpath -m`. Check the exit status.

~~~bash
"$ENTRY" --workspace "$ANCHOR" onboard inspect --host copilot-jetbrains --home "$AAG_HOME" --executable "$ENTRY" --scope "$SCOPE" --profile "$PROFILE" --window "$WINDOW" --mcp-file "$MCP_FILE"
~~~

Do not interpolate shell syntax or evaluate discovered text. If PowerShell
is explicitly permitted and selected, use `& $exe @arguments` and check
`$LASTEXITCODE`. Missing PATH alone needs no repair.

## Other channels when installation is needed

Check approved Python, uv, pipx, an existing venv and Git only as needed.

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
MCP support and presence of onboarding using action-specific help.
Use a compatible version approved for this environment. Show the exact source,
version, profile, target and changes before requesting installation authority.
Never execute the skill ZIP as an installer.

* **Approved offline kit**. Use the Windows x64 kit for this CPython minor
  and profile. Protect the file against replacement. Check its SHA-256 against
  a trusted independent digest **before** running it. Stop on any mismatch.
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
`onboard inspect --help` before continuing. An internal provenance label alone cannot
authenticate the downloaded package.
