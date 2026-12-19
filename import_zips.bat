@echo off
rem Import every PST EE Forever zip from a folder (default E:\ffDownloads) into packs\ and manifests\.
set SRC=%~1
if "%SRC%"=="" set SRC=E:\ffDownloads
for %%F in ("%SRC%\PST EE Forever *.zip" "%SRC%\pst_forever-hd-*.zip" "%SRC%\pst_forever-lighting*.zip" "%SRC%\pst_encounters-hd-*.zip") do (
  if exist "%%~F" python -I "%~dp0tools\import_zip.py" "%%~F"
)
