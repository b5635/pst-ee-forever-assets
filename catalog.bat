@echo off
rem Rewrites catalog\ (what is upscaled, what is not) and prints the summary.
python -I "%~dp0tools\catalog.py" %*
pause
