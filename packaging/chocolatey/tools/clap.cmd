@echo off
set "PYTHONPATH=%~dp0payload;%PYTHONPATH%"
python -m clap_compiler %*
