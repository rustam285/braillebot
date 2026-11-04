@echo off
rem chcp/findstr и пр. ищутся по PATH; в нормальной сессии Windows
rem System32 всегда доступен, но явные пути делают скрипт независимым
rem и от сломанного PATH
set "SYS=%SystemRoot%\System32"
rem Файл сохранен в кодировке CP866 (родная для русской cmd):
rem chcp 65001 + UTF-8 ломает парсер bat на многобайтовых символах,
rem а скобки в echo внутри if-блоков обязательно экранировать или
rem не использовать - незакавыченная ")" закрывает блок раньше срока
"%SYS%\chcp.com" 866 >nul
rem ============================================================================
rem  install_arduino_driver.bat - установка драйвера CH340/CH341 (WCH)
rem
rem  Матрица герконов подключается через Arduino-клон с USB-UART чипом
rem  CH340. Без этого драйвера Windows не создает для нее COM-порт:
rem  в диспетчере устройств висит "USB Serial" с кодом ошибки 28,
rem  а приложение бесконечно пишет "Попытка подключения к Arduino".
rem
rem  Запуск: двойной клик. Скрипт сам запросит права администратора
rem  (UAC), распакует официальный драйвер WCH CH341SER из driver\ и
rem  установит его через pnputil. Повторный запуск безвреден.
rem
rem  Ожидаемый результат: в диспетчере устройств появляется
rem  "USB-SERIAL CH340 (COMx)". Номер порта может быть любым -
rem  приложение находит матрицу по описанию порта, а не по номеру.
rem ============================================================================

setlocal
set "PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
set "ZIP=%~dp0driver\CH341SER.ZIP"
set "DST=%TEMP%\ch341ser_install"

rem -- Права администратора: установку драйвера без них не сделать -------
"%SYS%\net.exe" session >nul 2>&1
if errorlevel 1 (
    echo Запрос прав администратора: драйвер ставится на всю систему...
    "%PS%" -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

echo Поиск пакета драйвера: "%ZIP%"
if not exist "%ZIP%" (
    echo [ОШИБКА] Не найден driver\CH341SER.ZIP рядом со скриптом.
    echo В исходниках он лежит в app\driver\, в школьном дистрибутиве -
    echo рядом с BrailleBot.exe. Скачать пакет можно с сайта производителя:
    echo https://www.wch-ic.com/downloads/CH341SER_ZIP.html
    pause
    exit /b 1
)

echo Распаковка драйвера во временный каталог...
"%PS%" -NoProfile -Command "Expand-Archive -LiteralPath '%ZIP%' -DestinationPath '%DST%' -Force"
if errorlevel 1 (
    echo [ОШИБКА] Не удалось распаковать архив драйвера.
    pause
    exit /b 1
)

echo Установка драйвера - pnputil...
"%SYS%\pnputil.exe" /add-driver "%DST%\CH341SER\CH341SER.INF" /install
if errorlevel 1 (
    echo.
    echo [ОШИБКА] pnputil не смог установить драйвер. Запустите вручную
    echo установщик из распакованного архива: %DST%\CH341SER\SETUP.EXE
    pause
    exit /b 1
)

echo.
echo Готово. Состояние устройства матрицы - если она подключена:
"%PS%" -NoProfile -Command "Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -match 'VID_1A86' } | Format-Table Status, Class, FriendlyName -AutoSize"

echo Если выше есть строка "USB-SERIAL CH340 - COMx" со статусом OK -
echo драйвер работает. Если матрица еще не была подключена, подключите
echo ее и запустите этот скрипт еще раз для проверки.
echo.
pause
endlocal
