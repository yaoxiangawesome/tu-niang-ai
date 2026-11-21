@echo off
chcp 65001 >nul
cd /d %~dp0
title 兔娘 AI
python server.py
if errorlevel 1 pause
