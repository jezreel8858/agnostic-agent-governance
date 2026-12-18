[Setup]
AppId=AAGStandalone
AppName=Agnostic Agent Governance
AppVersion={#ReleaseVersion}
AppPublisher=Agnostic Agent Governance
AppPublisherURL=https://github.com/jezreel8858/agnostic-agent-governance
DefaultDirName={localappdata}\Programs\AAG
PrivilegesRequired=lowest
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0
WizardStyle=modern
DisableWelcomePage=no
DisableDirPage=no
DisableProgramGroupPage=yes
DisableFinishedPage=no
DisableReadyPage=no
AppendDefaultDirName=no
UsePreviousTasks=no
CloseApplications=no
RestartApplications=no
SetupMutex=AAGStandaloneSetup
ExtraDiskSpaceRequired={#PayloadSize}
Compression=lzma2/fast
SolidCompression=yes
LicenseFile={#Payload}\python\LICENSE.txt
#ifdef SignedBuild
SignTool=aagsign
SignedUninstaller=yes
#endif

[Languages]
Name: "ptBR"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Messages]
WelcomeLabel1=Agnostic Agent Governance {#ReleaseVersion}
#ifdef SignedBuild
WelcomeLabel2=Instale o AAG para governar tarefas de desenvolvimento na sua IDE.%n%nWindows x64, .NET Framework 4.8 e pasta pessoal gravável. Inclui Python privado, MCP e skills. Sem downloads. Feche os servidores AAG antes da manutenção.
#else
WelcomeLabel2=DESENVOLVIMENTO • SEM ASSINATURA%n%nInstale o AAG para governar tarefas de desenvolvimento na sua IDE. Use somente em ambiente de teste autorizado.%n%nWindows x64, .NET Framework 4.8 e pasta pessoal gravável. Inclui Python privado, MCP e skills. Feche os servidores AAG antes da manutenção.
#endif
FinishedLabel=Abra sua IDE e solicite ao agente que utilize a skill initialize-aag.

[Types]
Name: "complete"; Description: "Instalação completa"

[Components]
Name: "runtime"; Description: "AAG Runtime com Python privado e CLI"; Types: complete; Flags: fixed
Name: "mcp"; Description: "Servidor MCP local"; Types: complete; Flags: fixed
Name: "skills"; Description: "Skills canônicas e initialize-aag"; Types: complete; Flags: fixed

[Tasks]
Name: "jetbrains"; Description: "GitHub Copilot no IntelliJ IDEA"; GroupDescription: "Preparar skills pessoais"; Flags: unchecked
Name: "vscode"; Description: "GitHub Copilot no VS Code"; GroupDescription: "Preparar skills pessoais"; Flags: unchecked
Name: "codex"; Description: "Codex"; GroupDescription: "Preparar skills pessoais"; Flags: unchecked
Name: "claude"; Description: "Claude Code"; GroupDescription: "Preparar skills pessoais"; Flags: unchecked
Name: "copilotcli"; Description: "Copilot CLI"; GroupDescription: "Preparar skills pessoais"; Flags: unchecked

[Files]
Source: "{#Payload}\*"; DestDir: "{tmp}\aag"; Flags: dontcopy recursesubdirs

[Code]
var
  Maintenance: TInputOptionWizardPage;
  Migration: TInputFileWizardPage;
  Loaded, Planned: Boolean;
  Summary, Completion: String;

function Arg(Value: String): String;
begin
  if (Pos('"', Value) <> 0) or (Copy(Value, Length(Value), 1) = '\') then
    RaiseException('Revise o caminho selecionado.');
  Result := ' "' + Value + '"';
end;

function Report: String;
var Lines: TArrayOfString; I: Integer;
begin
  Result := '';
  if LoadStringsFromFile(ExpandConstant('{tmp}\report.txt'), Lines) then
    for I := 0 to GetArrayLength(Lines) - 1 do
      Result := Result + Lines[I] + #13#10;
  if Result = '' then Result := 'Falha no runtime. Verifique a permissão de execução em TEMP e o log.';
end;

function Run(Action, Home, Args: String; var Message: String): Boolean;
var Dir, Params: String; Status: Integer;
begin
  Dir := ExpandConstant('{tmp}');
  DeleteFile(Dir + '\report.txt');
  Params := '-I -B -X utf8 -m aag.adapters.standalone ' + Action + Arg(Home) + Arg(Dir) + Args;
  Result := Exec(Dir + '\aag\python\python.exe', Params, Dir, SW_HIDE, ewWaitUntilTerminated, Status)
            and (Status = 0);
  Message := Report;
  Log(Action + ' - ' + Message);
end;

procedure LoadPayload;
var Detected: String;
begin
  if Loaded then exit;
  ExtractTemporaryFiles('{tmp}\aag\*');
  if CompareText(GetSHA256OfFile(ExpandConstant('{tmp}\aag\manifest.json')), '{#ManifestHash}') <> 0 then
    RaiseException('Manifesto inválido. Obtenha o instalador verificado.');
  if not Run('detect', WizardDirValue, '', Detected) then RaiseException(Detected);
  WizardForm.SelectTasksLabel.Caption := 'Indícios locais (sem validar a IDE): ' + Detected;
  Loaded := True;
end;

procedure InitializeWizard;
var Mode: String;
begin
  Maintenance := CreateInputOptionPage(wpSelectDir, 'Instalação e manutenção',
    'Escolha como preparar este computador.', 'O instalador preserva projetos e histórico. A migração copia dados de um TOML com runtime explícito. Feche antes os servidores de origem.', True, False);
  Maintenance.Add('Instalar ou atualizar em pasta própria');
  Maintenance.Add('Reparar com nova cópia verificada');
  Maintenance.Add('Reverter à versão anterior compatível');
  Maintenance.Add('Migrar configuração e estado para nova instalação');
  Maintenance.SelectedValueIndex := 0;
  Mode := ExpandConstant('{param:AAGMODE|install}');
  if Mode = 'repair' then Maintenance.SelectedValueIndex := 1
  else if Mode = 'rollback' then Maintenance.SelectedValueIndex := 2
  else if Mode = 'migrate' then Maintenance.SelectedValueIndex := 3
  else if Mode <> 'install' then RaiseException('Modo de instalação inválido.');
  Migration := CreateInputFilePage(Maintenance.ID, 'Cópia para novo runtime',
    'Selecione o config.toml de origem.', 'A origem será preservada. Revise vínculos da IDE na primeira janela.');
  Migration.Add('Configuração de origem', 'TOML|*.toml', '.toml');
  Migration.Values[0] := ExpandConstant('{param:AAGCONFIG|}');
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := ((PageID = Migration.ID) and (Maintenance.SelectedValueIndex <> 3))
            or ((PageID = wpSelectTasks) and (Maintenance.SelectedValueIndex = 2));
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = wpSelectTasks then LoadPayload;
  if CurPageID = wpFinished then begin
    WizardForm.FinishedLabel.AutoSize := False;
    WizardForm.FinishedLabel.Height := ScaleY(180);
    WizardForm.FinishedLabel.Caption := Completion + #13#10 +
      'Abra sua IDE e solicite ao agente que utilize a skill initialize-aag.';
  end;
end;

function Arguments: String;
var Hosts, Mode, Config: String;
begin
  Hosts := '';
  Config := '';
  Mode := 'install';
  if Maintenance.SelectedValueIndex = 1 then Mode := 'repair';
  if Maintenance.SelectedValueIndex = 2 then Mode := 'rollback';
  if Maintenance.SelectedValueIndex = 3 then begin
    Config := Migration.Values[0];
    if Config = '' then RaiseException('Selecione o TOML de origem.');
  end;
  if Mode <> 'rollback' then begin
    if WizardIsTaskSelected('jetbrains') then Hosts := Hosts + ',copilot-jetbrains';
    if WizardIsTaskSelected('vscode') then Hosts := Hosts + ',copilot-vscode';
    if WizardIsTaskSelected('codex') then Hosts := Hosts + ',codex';
    if WizardIsTaskSelected('claude') then Hosts := Hosts + ',claude';
    if WizardIsTaskSelected('copilotcli') then Hosts := Hosts + ',copilot-cli';
  end;
  Result := Arg('{#ManifestHash}') + Arg(Copy(Hosts, 2, Length(Hosts))) + Arg(Mode) + Arg(Config);
end;

function Preview: Boolean;
var Previous: String;
begin
  LoadPayload;
  if RegQueryStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\AAGStandalone_is1',
      'InstallLocation', Previous) and (CompareText(RemoveBackslashUnlessRoot(Previous), WizardDirValue) <> 0) then begin
    Summary := 'Já existe AAG Standalone em ' + Previous + '. Selecione essa pasta para manutenção.';
    Result := False;
  end else
    Result := Run('plan', WizardDirValue, Arguments, Summary);
  Planned := Result;
end;

function UpdateReadyMemo(Space, NewLine, UserInfo, Dir, Typ, Components, Tasks, Group: String): String;
begin
  Preview;
  Result := Summary;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  WizardForm.PreparingLabel.Caption := 'Verificando os componentes e preparando o runtime privado...';
  if not Planned then
    if not Preview then begin Result := Summary; exit; end;
  WizardForm.PreparingLabel.Caption := 'Instalando AAG e skills, verificando MCP e ativando a versão...';
  if not Run('apply', WizardDirValue, Arguments, Completion) then Result := Completion;
  Planned := False;
end;

function InitializeUninstall: Boolean;
var Status: Integer; Home, Message: String;
begin
  Home := ExpandConstant('{app}');
  Result := Exec(Home + '\bin\aag.exe', '--stage-aag-uninstall' + Arg(ExpandConstant('{tmp}')),
    ExpandConstant('{tmp}'), SW_HIDE, ewWaitUntilTerminated, Status) and (Status = 0);
  if not Result then begin
    Message := 'Remoção incompleta. Feche o AAG e tente novamente. Se necessário, use Reparar no instalador confiável e repita a remoção.' + #13#10 + Report;
    Log(Message);
    if not UninstallSilent then MsgBox(Message, mbError, MB_OK);
  end;
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var Message: String;
begin
  if Step = usUninstall then begin
    if not Run('remove', ExpandConstant('{app}'), '', Message) then RaiseException(Message);
    if not UninstallSilent then MsgBox(Message, mbInformation, MB_OK);
  end;
end;
