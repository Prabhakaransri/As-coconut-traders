@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>&1 || (echo Python 3 is required from python.org & pause & exit /b 1)
py -3 -m pip install --upgrade -r requirements-build.txt
if errorlevel 1 goto failed
py -3 -m compileall -q .
if errorlevel 1 goto failed
py -3 -m unittest discover -s tests -v
if errorlevel 1 goto failed
py -3 RUN_AUTOMATED_TESTS.py
if errorlevel 1 goto failed
py -3 -m PyInstaller --noconfirm --clean ASCT.spec
if errorlevel 1 goto failed
py -3 tests\windows_smoke.py
if errorlevel 1 goto failed
echo SUCCESS: dist\AS_Coconut_Traders_Billing\ASCT_AllInOne.exe, ASCT_Sales.exe, ASCT_Stock.exe, ASCT_Owner.exe
pause
exit /b 0
:failed
echo BUILD FAILED. Review the error above.
pause
exit /b 1
