@echo off
rem SPDX-License-Identifier: GPL-2.0-or-later
rem
rem Run the plugin tests with the Python interpreter shipped with QGIS on Windows.
rem
rem The QGIS environment scripts reset PYTHONPATH, so it is rebuilt here after
rem they have run. Extra packages (pytest, rasterio, pystac-client) go in a
rem separate folder, installed once with:
rem
rem   "%QGIS_ROOT%\bin\python-qgis.bat" -m pip install --target "%PV_PLUGIN_DEPS%" ^
rem       pytest pytest-cov rasterio pystac-client
rem
rem Usage:  scripts\run_plugin_tests.bat [pytest arguments]
rem
rem   QGIS_ROOT       QGIS installation, default C:\Program Files\QGIS 4.0.0
rem   PV_PLUGIN_DEPS  folder holding the extra packages

setlocal
if not defined QGIS_ROOT set "QGIS_ROOT=C:\Program Files\QGIS 4.0.0"
if not defined PV_PLUGIN_DEPS set "PV_PLUGIN_DEPS=%USERPROFILE%\.venvs\qgis4-plugin-deps"
set "REPOSITORY=%~dp0.."

call "%QGIS_ROOT%\bin\o4w_env.bat"
call "%QGIS_ROOT%\bin\qt6_env.bat"
set "PATH=%OSGEO4W_ROOT%\apps\qgis\bin;%PATH%"
set "QGIS_PREFIX_PATH=%OSGEO4W_ROOT:\=/%/apps/qgis"
set "PYTHONPATH=%OSGEO4W_ROOT%\apps\qgis\python;%PV_PLUGIN_DEPS%;%REPOSITORY%\src;%REPOSITORY%"
set "QT_QPA_PLATFORM=offscreen"

cd /d "%REPOSITORY%"
python -m pytest tests/plugin -p no:cacheprovider %*
