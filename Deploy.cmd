@echo off
setlocal
cd /d "%~dp0"
echo LectureLens - publish the Python web app
echo Installing the deployment client in a separate environment...
if not exist ".publish-env\Scripts\python.exe" (
  python -m venv .publish-env || goto failed
)
".publish-env\Scripts\python.exe" -m pip install --disable-pip-version-check --quiet modal==1.7.1 || goto failed
".publish-env\Scripts\python.exe" publish.py || goto failed
pause
exit /b 0
:failed
echo.
echo Setup stopped. Use Python 3.12 or 3.13 and check the message above.
echo Do not share any secrets or sign-in links.
pause
exit /b 1
