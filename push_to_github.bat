@echo off
rem Usage: push_to_github.bat https://github.com/<you>/<repository>.git
rem Pushes this folder to a NEW, EMPTY GitHub repository (no README, no licence), branch "main".
rem When GitHub asks for a password, give a personal access token, not your account password.
setlocal EnableExtensions
cd /d "%~dp0"
set "URL=%~1"
if "%URL%"=="" (
  echo Usage: push_to_github.bat https://github.com/^<you^>/^<repository^>.git
  exit /b 2
)
echo %URL% | findstr /R /C:"^https://github\.com/.*/.*\.git" /C:"^git@github\.com:.*/.*\.git" >nul
if errorlevel 1 (
  echo That does not look like a GitHub repository URL: %URL%
  exit /b 2
)
where git >nul 2>nul
if errorlevel 1 (
  echo git is not installed. Install it from https://git-scm.com and run this again.
  exit /b 1
)

if not exist ".git" git init -q || exit /b 1
git symbolic-ref HEAD refs/heads/main >nul 2>nul || git checkout -q -B main
git config user.name >nul 2>nul || git config user.name "%USERNAME%"
git config user.email >nul 2>nul || git config user.email "%USERNAME%@users.noreply.github.com"

git add -A || exit /b 1
rem safety: never push secrets or local databases, even if .gitignore was edited
git diff --cached --name-only | findstr /R /C:"^\.env$" /C:"/\.env$" /C:"\.env\.[a-z]*$" /C:"\.db$" /C:"\.db-wal$" /C:"\.db-shm$" | findstr /V /C:".env.example" >nul
if not errorlevel 1 (
  echo Refusing to push: a .env file or local database is staged. Remove it and run this again.
  git reset -q
  exit /b 1
)

git diff --cached --quiet
if errorlevel 1 (
  git rev-parse -q --verify HEAD >nul 2>nul
  if errorlevel 1 (
    git commit -q -m "Initial commit: TITAN maintenance window planner" || exit /b 1
  ) else (
    git commit -q -m "Update TITAN" || exit /b 1
  )
) else (
  echo Nothing new to commit.
)

git remote get-url origin >nul 2>nul
if errorlevel 1 (
  git remote add origin "%URL%"
) else (
  git remote set-url origin "%URL%"
)
echo Pushing to %URL% ^(branch main^). If asked for a password, paste a personal access token.
git push -u origin main
if errorlevel 1 (
  echo Push failed. Check that the repository exists, is empty, and that you used a personal access token.
  exit /b 1
)
echo Done.
endlocal
