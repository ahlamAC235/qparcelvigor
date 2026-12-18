<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE TS>
<!-- SPDX-License-Identifier: GPL-2.0-or-later -->
<TS version="2.1" language="en" sourcelanguage="en">
    <context>
        <name>ParcelVigorDockWidget</name>
        <message>
            <source>Parcel</source>
            <translation>Parcel</translation>
        </message>
        <message>
            <source>Section</source>
            <translation>Section</translation>
        </message>
        <message>
            <source>NDVI N-1</source>
            <translation>NDVI N-1</translation>
        </message>
        <message>
            <source>NDVI N</source>
            <translation>NDVI N</translation>
        </message>
        <message>
            <source>Change %</source>
            <translation>Change %</translation>
        </message>
        <message>
            <source>No PostGIS connection is configured in QGIS. Create one in the Browser panel (PostgreSQL, New Connection...), then press Refresh.</source>
            <translation>No PostGIS connection is configured in QGIS. Create one in the Browser panel (PostgreSQL, New Connection...), then press Refresh.</translation>
        </message>
        <message>
            <source>The QParcelVigor Processing provider is not loaded.</source>
            <translation>The QParcelVigor Processing provider is not loaded.</translation>
        </message>
        <message>
            <source>Looking for drops above {threshold} % in {year}...</source>
            <translation>Looking for drops above {threshold} % in {year}...</translation>
        </message>
        <message>
            <source>Cancelling...</source>
            <translation>Cancelling...</translation>
        </message>
        <message>
            <source>The detection failed or was cancelled. See the Processing log.</source>
            <translation>The detection failed or was cancelled. See the Processing log.</translation>
        </message>
        <message>
            <source>The detection returned no layer.</source>
            <translation>The detection returned no layer.</translation>
        </message>
        <message>
            <source>{count} parcels found.</source>
            <translation>{count} parcels found.</translation>
        </message>
        <message>
            <source>Vigor drops {year}</source>
            <translation>Vigor drops {year}</translation>
        </message>
        <message>
            <source>Loading...</source>
            <translation>Loading...</translation>
        </message>
        <message>
            <source>Cannot read the time series: {error}</source>
            <translation>Cannot read the time series: {error}</translation>
        </message>
        <message>
            <source>No data.</source>
            <translation>No data.</translation>
        </message>
        <message>
            <source>No observation for this parcel.</source>
            <translation>No observation for this parcel.</translation>
        </message>
        <message>
            <source>Reading NDVI time series</source>
            <translation>Reading NDVI time series</translation>
        </message>
    </context>
    <context>
        <name>ParcelVigorDockWidgetBase</name>
        <message>
            <source>Parcel vigor</source>
            <translation>Parcel vigor</translation>
        </message>
        <message>
            <source>C&amp;onnection:</source>
            <translation>C&amp;onnection:</translation>
        </message>
        <message>
            <source>PostGIS connection saved in the QGIS Browser</source>
            <translation>PostGIS connection saved in the QGIS Browser</translation>
        </message>
        <message>
            <source>R&amp;efresh</source>
            <translation>R&amp;efresh</translation>
        </message>
        <message>
            <source>Reload the list of PostGIS connections</source>
            <translation>Reload the list of PostGIS connections</translation>
        </message>
        <message>
            <source>&amp;Schema:</source>
            <translation>&amp;Schema:</translation>
        </message>
        <message>
            <source>&amp;Year:</source>
            <translation>&amp;Year:</translation>
        </message>
        <message>
            <source>Reference year, compared with the year before</source>
            <translation>Reference year, compared with the year before</translation>
        </message>
        <message>
            <source>&amp;Threshold:</source>
            <translation>&amp;Threshold:</translation>
        </message>
        <message>
            <source>Minimum drop of seasonal NDVI, in percent of the previous year</source>
            <translation>Minimum drop of seasonal NDVI, in percent of the previous year</translation>
        </message>
        <message>
            <source> %</source>
            <translation> %</translation>
        </message>
        <message>
            <source>&amp;Run</source>
            <translation>&amp;Run</translation>
        </message>
        <message>
            <source>&amp;Cancel</source>
            <translation>&amp;Cancel</translation>
        </message>
        <message>
            <source>Parcels with the largest drops</source>
            <translation>Parcels with the largest drops</translation>
        </message>
        <message>
            <source>Log</source>
            <translation>Log</translation>
        </message>
    </context>
    <context>
        <name>QParcelVigor</name>
        <message>
            <source>Check the user name and password of the QGIS connection {name}: in the Browser panel, right-click it, choose Edit Connection, enter them and tick Store, or select an authentication configuration.</source>
            <translation>Check the user name and password of the QGIS connection {name}: in the Browser panel, right-click it, choose Edit Connection, enter them and tick Store, or select an authentication configuration.</translation>
        </message>
        <message>
            <source>Vegetation vigor</source>
            <translation>Vegetation vigor</translation>
        </message>
        <message>
            <source>PostGIS connection</source>
            <translation>PostGIS connection</translation>
        </message>
        <message>
            <source>Schema</source>
            <translation>Schema</translation>
        </message>
        <message>
            <source>Compute NDVI for parcels</source>
            <translation>Compute NDVI for parcels</translation>
        </message>
        <message>
            <source>Searches the Sentinel-2 L2A scenes covering the parcels between the two dates, masks clouds, shadows and snow with the scene classification layer, and stores the mean, median and standard deviation of NDVI for every parcel and scene in the ndvi_observations table.

Running it again over the same dates updates the rows in place, so it is safe to repeat. Cancelling keeps the scenes already processed.

Maximum cloud cover filters whole scenes (catalogue value, in percent). Leave the commune code empty to process every parcel of the schema.</source>
            <translation>Searches the Sentinel-2 L2A scenes covering the parcels between the two dates, masks clouds, shadows and snow with the scene classification layer, and stores the mean, median and standard deviation of NDVI for every parcel and scene in the ndvi_observations table.

Running it again over the same dates updates the rows in place, so it is safe to repeat. Cancelling keeps the scenes already processed.

Maximum cloud cover filters whole scenes (catalogue value, in percent). Leave the commune code empty to process every parcel of the schema.</translation>
        </message>
        <message>
            <source>Start date</source>
            <translation>Start date</translation>
        </message>
        <message>
            <source>End date</source>
            <translation>End date</translation>
        </message>
        <message>
            <source>Maximum cloud cover (%)</source>
            <translation>Maximum cloud cover (%)</translation>
        </message>
        <message>
            <source>Commune code (INSEE)</source>
            <translation>Commune code (INSEE)</translation>
        </message>
        <message>
            <source>Summary</source>
            <translation>Summary</translation>
        </message>
        <message>
            <source>Scenes processed</source>
            <translation>Scenes processed</translation>
        </message>
        <message>
            <source>Parcels measured</source>
            <translation>Parcels measured</translation>
        </message>
        <message>
            <source>Observations written</source>
            <translation>Observations written</translation>
        </message>
        <message>
            <source>Both dates are required.</source>
            <translation>Both dates are required.</translation>
        </message>
        <message>
            <source>The end date is before the start date.</source>
            <translation>The end date is before the start date.</translation>
        </message>
        <message>
            <source>Cancelled. Scenes processed before the cancellation are kept.</source>
            <translation>Cancelled. Scenes processed before the cancellation are kept.</translation>
        </message>
        <message>
            <source>Detect vigor drops</source>
            <translation>Detect vigor drops</translation>
        </message>
        <message>
            <source>Compares the seasonal NDVI (median from April to September) of the reference year with the previous year, and returns the parcels whose NDVI fell by more than the threshold, in percent of the previous year.

The output layer has both seasonal values, the absolute change and the relative change, and is styled from small to large drops with a colour-blind-safe palette.

Run 'Compute NDVI for parcels' first, over both seasons.</source>
            <translation>Compares the seasonal NDVI (median from April to September) of the reference year with the previous year, and returns the parcels whose NDVI fell by more than the threshold, in percent of the previous year.

The output layer has both seasonal values, the absolute change and the relative change, and is styled from small to large drops with a colour-blind-safe palette.

Run 'Compute NDVI for parcels' first, over both seasons.</translation>
        </message>
        <message>
            <source>Reference year</source>
            <translation>Reference year</translation>
        </message>
        <message>
            <source>Minimum drop (%)</source>
            <translation>Minimum drop (%)</translation>
        </message>
        <message>
            <source>Vigor drops</source>
            <translation>Vigor drops</translation>
        </message>
        <message>
            <source>Number of parcels</source>
            <translation>Number of parcels</translation>
        </message>
        <message>
            <source>{count} parcels lost more than {threshold} % between {previous} and {year}.</source>
            <translation>{count} parcels lost more than {threshold} % between {previous} and {year}.</translation>
        </message>
        <message>
            <source>The QGIS connection {name} has no stored user name or password. In the Browser panel, right-click it, choose Edit Connection, enter them and tick Store, or select an authentication configuration.</source>
            <translation>The QGIS connection {name} has no stored user name or password. In the Browser panel, right-click it, choose Edit Connection, enter them and tick Store, or select an authentication configuration.</translation>
        </message>
        <message>
            <source>Parcel vigor panel</source>
            <translation>Parcel vigor panel</translation>
        </message>
        <message>
            <source>Show the parcels with the largest NDVI drops</source>
            <translation>Show the parcels with the largest NDVI drops</translation>
        </message>
        <message>
            <source>QParcelVigor - parcel vegetation vigor</source>
            <translation>QParcelVigor - parcel vegetation vigor</translation>
        </message>
    </context>
    <context>
        <name>TimeSeriesChart</name>
        <message>
            <source>Select a parcel to see its NDVI time series.</source>
            <translation>Select a parcel to see its NDVI time series.</translation>
        </message>
        <message>
            <source>NDVI time series chart</source>
            <translation>NDVI time series chart</translation>
        </message>
        <message>
            <source>{count} observations</source>
            <translation>{count} observations</translation>
        </message>
        <message>
            <source>{day}: NDVI {value}</source>
            <translation>{day}: NDVI {value}</translation>
        </message>
    </context>
</TS>
