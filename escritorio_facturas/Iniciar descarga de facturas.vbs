Option Explicit
Dim fso, carpeta, python, shell
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
carpeta = fso.GetParentFolderName(WScript.ScriptFullName)
python = fso.BuildPath(carpeta, ".venv\Scripts\pythonw.exe")
If Not fso.FileExists(python) Then
  MsgBox "Primero ejecuta Instalar.bat.", 48, "Descarga de facturas"
  WScript.Quit 1
End If
shell.CurrentDirectory = carpeta
shell.Run Chr(34) & python & Chr(34) & " " & Chr(34) & fso.BuildPath(carpeta, "facturas_escritorio.py") & Chr(34), 0, False
