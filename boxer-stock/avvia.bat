@echo off
rem Boxer Stock - doppio clic per avviare. Puoi anche trascinare un file CSV sopra questa icona.
chcp 65001 >nul
cd /d "%~dp0"
title Boxer Stock

set "PY="
py -3 --version >nul 2>nul && set "PY=py -3"
if not defined PY (
  python --version >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo.
  echo  Python non trovato.
  echo  Installalo da https://www.python.org/downloads/  ^(spunta "Add python.exe to PATH"^)
  echo  poi chiudi e riapri questa finestra.
  echo.
  pause
  exit /b 1
)

if not "%~1"=="" (
  %PY% boxer_stock.py "%~1"
  echo.
  pause
  exit /b
)

:menu
cls
echo.
echo  ==============================================
echo    BOXER STOCK - valutazione lotti ricambi BMW
echo  ==============================================
echo.
echo    1  Analizza codici.csv
echo    2  Demo con dati finti (senza internet)
echo    3  Verifica le chiavi eBay
echo    4  Storico prezzi di un pezzo
echo    5  Apri la cartella dei report
echo    6  Esegui i test
echo    7  Analizza codici.csv SENZA internet (solo venduti.csv)
echo.
echo    SORVEGLIANZA QUOTIDIANA (tutti gli eBay europei, mail)
echo    8  Demo della sorveglianza (senza internet, senza mail)
echo    9  Manda una mail di prova
echo    S  Fai partire la sorveglianza adesso
echo    C  Controlla le mail di avviso (Kleinanzeigen, Subito...)
echo    A  Pianifica: parte da sola agli orari di sorveglia.ini
echo    B  Togli la pianificazione
echo.
echo    E  Esci
echo.
choice /c 123456789SABEC /n /m "  Scegli: "
if errorlevel 14 goto provaavvisi
if errorlevel 13 exit /b
if errorlevel 12 goto togli
if errorlevel 11 goto pianifica
if errorlevel 10 goto sorveglia
if errorlevel 9 goto provamail
if errorlevel 8 goto demosorv
if errorlevel 7 goto offline
if errorlevel 6 goto test
if errorlevel 5 goto cartella
if errorlevel 4 goto storico
if errorlevel 3 goto chiavi
if errorlevel 2 goto demo
if errorlevel 1 goto analizza

:offline
if not exist codici.csv goto analizza
%PY% boxer_stock.py codici.csv --offline
echo.
pause
goto menu

:analizza
if not exist codici.csv (
  echo.
  echo  Manca codici.csv. Copia codici_esempio.csv, rinominalo codici.csv
  echo  e scrivi la lista dei pezzi ^(si apre con Excel^).
  echo.
  pause
  goto menu
)
set "COSTI="
set /p COSTI="  Costi fissi per prendere il lotto in euro (Invio = 0): "
if "%COSTI%"=="" set "COSTI=0"
%PY% boxer_stock.py codici.csv --costi-lotto %COSTI%
echo.
pause
goto menu

:demo
%PY% boxer_stock.py --demo
echo.
pause
goto menu

:chiavi
%PY% boxer_stock.py --verifica-chiavi
echo.
pause
goto menu

:storico
set "PEZZO="
set /p PEZZO="  Codice o descrizione del pezzo: "
if not "%PEZZO%"=="" %PY% boxer_stock.py --storico "%PEZZO%"
echo.
pause
goto menu

:cartella
if not exist report mkdir report
start "" "%~dp0report"
goto menu

:test
%PY% -m unittest discover -s tests
echo.
pause
goto menu

:demosorv
%PY% boxer_stock.py --sorveglia --demo
echo.
pause
goto menu

:provamail
%PY% boxer_stock.py --prova-mail
echo.
echo  Le impostazioni sono in sorveglia.ini (si apre con il Blocco note),
echo  la password per le app del mittente in mail_password.txt
echo.
pause
goto menu

:sorveglia
%PY% boxer_stock.py --sorveglia
echo.
pause
goto menu

:pianifica
%PY% boxer_stock.py --pianifica
echo.
pause
goto menu

:togli
%PY% boxer_stock.py --rimuovi-pianificazione
echo.
pause
goto menu

:provaavvisi
%PY% boxer_stock.py --prova-avvisi
echo.
pause
goto menu
