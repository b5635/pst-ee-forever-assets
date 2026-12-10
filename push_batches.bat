@echo off
rem Commit and push everything new in batches under the 2 GB push limit.
python -I "%~dp0tools\push_batches.py" %*
