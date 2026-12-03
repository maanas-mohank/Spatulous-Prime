@echo off
rem Start the robot from a Windows laptop and open its website.
rem Double-click this file, or run it from PowerShell / cmd.
rem It finds the Pi on whatever network you're on, starts the robot over SSH,
rem and opens the website as soon as it's up. Close this window or press
rem Ctrl+C in it to stop the robot.
rem
rem Options (all optional):
rem   start-robot.cmd -PiHost 192.168.1.50   use this address instead of RPi.local
rem   start-robot.cmd -PiUser someone        different username on the Pi
rem   start-robot.cmd -FindOnly              just find and print the Pi's address
rem
rem The real work is in start-robot.ps1 next to this file. -ExecutionPolicy Bypass
rem applies to this one run only; it doesn't change any Windows settings.

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-robot.ps1" %*
echo.
pause
