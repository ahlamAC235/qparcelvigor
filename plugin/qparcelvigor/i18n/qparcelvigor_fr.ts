<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE TS>
<!-- SPDX-License-Identifier: GPL-2.0-or-later -->
<TS version="2.1" language="fr" sourcelanguage="en">
    <context>
        <name>ParcelVigorDockWidget</name>
        <message>
            <source>Parcel</source>
            <translation>Parcelle</translation>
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
            <translation>Variation %</translation>
        </message>
        <message>
            <source>No PostGIS connection is configured in QGIS. Create one in the Browser panel (PostgreSQL, New Connection...), then press Refresh.</source>
            <translation>Aucune connexion PostGIS n'est configurée dans QGIS. Créez-en une dans le panneau Explorateur (PostgreSQL, Nouvelle connexion...), puis cliquez sur Actualiser.</translation>
        </message>
        <message>
            <source>The QParcelVigor Processing provider is not loaded.</source>
            <translation>Le fournisseur de traitements QParcelVigor n'est pas chargé.</translation>
        </message>
        <message>
            <source>Looking for drops above {threshold} % in {year}...</source>
            <translation>Recherche des baisses supérieures à {threshold} % en {year}...</translation>
        </message>
        <message>
            <source>Cancelling...</source>
            <translation>Annulation...</translation>
        </message>
        <message>
            <source>The detection failed or was cancelled. See the Processing log.</source>
            <translation>La détection a échoué ou a été annulée. Consultez le journal des traitements.</translation>
        </message>
        <message>
            <source>The detection returned no layer.</source>
            <translation>La détection n'a renvoyé aucune couche.</translation>
        </message>
        <message>
            <source>{count} parcels found.</source>
            <translation>{count} parcelles trouvées.</translation>
        </message>
        <message>
            <source>Vigor drops {year}</source>
            <translation>Baisses de vigueur {year}</translation>
        </message>
        <message>
            <source>Loading...</source>
            <translation>Chargement...</translation>
        </message>
        <message>
            <source>Cannot read the time series: {error}</source>
            <translation>Impossible de lire la série temporelle : {error}</translation>
        </message>
        <message>
            <source>No data.</source>
            <translation>Aucune donnée.</translation>
        </message>
        <message>
            <source>No observation for this parcel.</source>
            <translation>Aucune observation pour cette parcelle.</translation>
        </message>
        <message>
            <source>Reading NDVI time series</source>
            <translation>Lecture de la série temporelle NDVI</translation>
        </message>
    </context>
    <context>
        <name>ParcelVigorDockWidgetBase</name>
        <message>
            <source>Parcel vigor</source>
            <translation>Vigueur des parcelles</translation>
        </message>
        <message>
            <source>C&amp;onnection:</source>
            <translation>C&amp;onnexion :</translation>
        </message>
        <message>
            <source>PostGIS connection saved in the QGIS Browser</source>
            <translation>Connexion PostGIS enregistrée dans l'Explorateur QGIS</translation>
        </message>
        <message>
            <source>R&amp;efresh</source>
            <translation>A&amp;ctualiser</translation>
        </message>
        <message>
            <source>Reload the list of PostGIS connections</source>
            <translation>Recharger la liste des connexions PostGIS</translation>
        </message>
        <message>
            <source>&amp;Schema:</source>
            <translation>&amp;Schéma :</translation>
        </message>
        <message>
            <source>&amp;Year:</source>
            <translation>A&amp;nnée :</translation>
        </message>
        <message>
            <source>Reference year, compared with the year before</source>
            <translation>Année de référence, comparée à l'année précédente</translation>
        </message>
        <message>
            <source>&amp;Threshold:</source>
            <translation>Se&amp;uil :</translation>
        </message>
        <message>
            <source>Minimum drop of seasonal NDVI, in percent of the previous year</source>
            <translation>Baisse minimale du NDVI saisonnier, en pourcentage de l'année précédente</translation>
        </message>
        <message>
            <source> %</source>
            <translation> %</translation>
        </message>
        <message>
            <source>&amp;Run</source>
            <translation>&amp;Lancer</translation>
        </message>
        <message>
            <source>&amp;Cancel</source>
            <translation>&amp;Annuler</translation>
        </message>
        <message>
            <source>Parcels with the largest drops</source>
            <translation>Parcelles aux plus fortes baisses</translation>
        </message>
        <message>
            <source>Log</source>
            <translation>Journal</translation>
        </message>
    </context>
    <context>
        <name>QParcelVigor</name>
        <message>
            <source>Check the user name and password of the QGIS connection {name}: in the Browser panel, right-click it, choose Edit Connection, enter them and tick Store, or select an authentication configuration.</source>
            <translation>Vérifiez le nom d'utilisateur et le mot de passe de la connexion QGIS {name} : dans le panneau Explorateur, faites un clic droit dessus, choisissez Modifier la connexion, saisissez-les et cochez Stocker, ou sélectionnez une configuration d'authentification.</translation>
        </message>
        <message>
            <source>Vegetation vigor</source>
            <translation>Vigueur de la végétation</translation>
        </message>
        <message>
            <source>PostGIS connection</source>
            <translation>Connexion PostGIS</translation>
        </message>
        <message>
            <source>Schema</source>
            <translation>Schéma</translation>
        </message>
        <message>
            <source>Compute NDVI for parcels</source>
            <translation>Calculer le NDVI des parcelles</translation>
        </message>
        <message>
            <source>Searches the Sentinel-2 L2A scenes covering the parcels between the two dates, masks clouds, shadows and snow with the scene classification layer, and stores the mean, median and standard deviation of NDVI for every parcel and scene in the ndvi_observations table.

Running it again over the same dates updates the rows in place, so it is safe to repeat. Cancelling keeps the scenes already processed.

Maximum cloud cover filters whole scenes (catalogue value, in percent). Leave the commune code empty to process every parcel of the schema.</source>
            <translation>Recherche les scènes Sentinel-2 L2A couvrant les parcelles entre les deux dates, masque les nuages, les ombres et la neige à l'aide de la couche de classification de scène, puis enregistre la moyenne, la médiane et l'écart type du NDVI de chaque parcelle et de chaque scène dans la table ndvi_observations.

Relancer le calcul sur les mêmes dates met les lignes à jour sans créer de doublon : il peut donc être répété sans risque. L'annulation conserve les scènes déjà traitées.

La couverture nuageuse maximale filtre des scènes entières (valeur du catalogue, en pourcentage). Laissez le code commune vide pour traiter toutes les parcelles du schéma.</translation>
        </message>
        <message>
            <source>Start date</source>
            <translation>Date de début</translation>
        </message>
        <message>
            <source>End date</source>
            <translation>Date de fin</translation>
        </message>
        <message>
            <source>Maximum cloud cover (%)</source>
            <translation>Couverture nuageuse maximale (%)</translation>
        </message>
        <message>
            <source>Commune code (INSEE)</source>
            <translation>Code commune (INSEE)</translation>
        </message>
        <message>
            <source>Summary</source>
            <translation>Résumé</translation>
        </message>
        <message>
            <source>Scenes processed</source>
            <translation>Scènes traitées</translation>
        </message>
        <message>
            <source>Parcels measured</source>
            <translation>Parcelles mesurées</translation>
        </message>
        <message>
            <source>Observations written</source>
            <translation>Observations enregistrées</translation>
        </message>
        <message>
            <source>Both dates are required.</source>
            <translation>Les deux dates sont obligatoires.</translation>
        </message>
        <message>
            <source>The end date is before the start date.</source>
            <translation>La date de fin est antérieure à la date de début.</translation>
        </message>
        <message>
            <source>Cancelled. Scenes processed before the cancellation are kept.</source>
            <translation>Annulé. Les scènes traitées avant l'annulation sont conservées.</translation>
        </message>
        <message>
            <source>Detect vigor drops</source>
            <translation>Détecter les baisses de vigueur</translation>
        </message>
        <message>
            <source>Compares the seasonal NDVI (median from April to September) of the reference year with the previous year, and returns the parcels whose NDVI fell by more than the threshold, in percent of the previous year.

The output layer has both seasonal values, the absolute change and the relative change, and is styled from small to large drops with a colour-blind-safe palette.

Run 'Compute NDVI for parcels' first, over both seasons.</source>
            <translation>Compare le NDVI saisonnier (médiane d'avril à septembre) de l'année de référence avec celui de l'année précédente, et renvoie les parcelles dont le NDVI a baissé de plus que le seuil, en pourcentage de l'année précédente.

La couche de sortie contient les deux valeurs saisonnières, la variation absolue et la variation relative. Elle est symbolisée des plus faibles aux plus fortes baisses avec une palette adaptée aux daltoniens.

Lancez d'abord « Calculer le NDVI des parcelles » sur les deux saisons.</translation>
        </message>
        <message>
            <source>Reference year</source>
            <translation>Année de référence</translation>
        </message>
        <message>
            <source>Minimum drop (%)</source>
            <translation>Baisse minimale (%)</translation>
        </message>
        <message>
            <source>Vigor drops</source>
            <translation>Baisses de vigueur</translation>
        </message>
        <message>
            <source>Number of parcels</source>
            <translation>Nombre de parcelles</translation>
        </message>
        <message>
            <source>{count} parcels lost more than {threshold} % between {previous} and {year}.</source>
            <translation>{count} parcelles ont perdu plus de {threshold} % entre {previous} et {year}.</translation>
        </message>
        <message>
            <source>The QGIS connection {name} has no stored user name or password. In the Browser panel, right-click it, choose Edit Connection, enter them and tick Store, or select an authentication configuration.</source>
            <translation>La connexion QGIS {name} n'a ni nom d'utilisateur ni mot de passe enregistré. Dans le panneau Explorateur, faites un clic droit dessus, choisissez Modifier la connexion, saisissez-les et cochez Stocker, ou sélectionnez une configuration d'authentification.</translation>
        </message>
        <message>
            <source>Parcel vigor panel</source>
            <translation>Panneau de vigueur des parcelles</translation>
        </message>
        <message>
            <source>Show the parcels with the largest NDVI drops</source>
            <translation>Afficher les parcelles aux plus fortes baisses de NDVI</translation>
        </message>
        <message>
            <source>QParcelVigor - parcel vegetation vigor</source>
            <translation>QParcelVigor - vigueur de la végétation des parcelles</translation>
        </message>
    </context>
    <context>
        <name>TimeSeriesChart</name>
        <message>
            <source>Select a parcel to see its NDVI time series.</source>
            <translation>Sélectionnez une parcelle pour afficher sa série temporelle NDVI.</translation>
        </message>
        <message>
            <source>NDVI time series chart</source>
            <translation>Graphique de série temporelle NDVI</translation>
        </message>
        <message>
            <source>{count} observations</source>
            <translation>{count} observations</translation>
        </message>
        <message>
            <source>{day}: NDVI {value}</source>
            <translation>{day} : NDVI {value}</translation>
        </message>
    </context>
</TS>
