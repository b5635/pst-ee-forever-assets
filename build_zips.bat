@echo off
rem Rebuild every zip into dist\ (what the GitHub release does). Parts over 1900 MB are split.
python -I "%~dp0tools\build_zip.py" --all --split 1900
