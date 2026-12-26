# DomoLink Électroménager

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2024.6%2B-blue.svg)](https://www.home-assistant.io/)

**DomoLink Électroménager** est une intégration Home Assistant unifiée multi-marques permettant de superviser et piloter l'ensemble de votre gros et petit électroménager (19 écosystèmes supportés) depuis un tableau de bord unique à thème sombre glassmorphism.

> **English summary below** — Unified multi-brand Home Assistant integration for 19 appliance ecosystems, featuring a dark glassmorphism dashboard with Room / Category / Brand grouping, local & cloud adapters, and a detailed 4-tab control pop-in.

---

## ✨ Fonctionnalités principales / Key Features

- **19 écosystèmes unifiés** dans une seule intégration multi-comptes (`ApplianceRegistry`) : ajoutez autant de marques et d'appareils que nécessaire.
- **Panneau latéral unifié `<domolink-electromenager-panel>`** :
  - **Sélecteur de vue 3 modes** : **Par Pièce** (`room`), **Par Catégorie** (`category`), **Par Marque** (`brand`).
  - **KPIs temps réel** : nombre d'appareils, cycles actifs, puissance instantanée (W), alertes & consommables.
  - **Filtres rapides & recherche instantanée** : `Tous`, `En cours`, `Alertes`, filtres par catégorie, recherche par nom/marque/modèle/pièce.
  - **Cartes synthétiques par catégorie** : illustrations SVG dédiées, badge marque, mode de connexion (`Local`, `MQTT`, `WS`, `Cloud`), barre de progression animée, compte à rebours `HH:MM` et actions rapides (`Démarrer`, `Pause`, `Nettoyer`, `Base`).
  - **Pop-in détaillée à 4 onglets** :
    1. **Pilotage & Programmes** : sélection de programme, température, options, départ différé, démarrage/pause/arrêt, sécurité enfant, commandes station robot, alerte `remote_start_ready`.
    2. **État & Télémétrie** : phases détaillées, zones multi-températures (`extra.zones`), qualité de l'air (`extra.air_quality` : AQI, PM2.5, PM10, VOC, NO₂, CO₂, HCHO), nettoyage par pièce (`extra.rooms`), centre de cuisson Thermomix (`extra.cooking_center`).
    3. **Consommables & Entretien** : jauges de santé (`remaining_pct`) et réinitialisation en un clic (`reset_consumable`).
    4. **Énergie & Alertes** : puissance instantanée, énergie par cycle/totale, eau par cycle, alertes actives.
  - **Barre Smart Features** : tiroir d'entretien consolidé (consommables ≤ 25 %), bouton global **Mode Vacances** pour les réfrigérateurs compatibles, et suggestion **Solaire / Heures Creuses**.
  - **Rafraîchissement adaptatif** : toutes les 10 s lorsqu'un cycle est actif, toutes les 30 s sinon.

---

## 🏷️ Les 19 marques supportées / Supported Brands

| Clé (`brand`) | Écosystème / Marques | Catégories & Fonctionnalités `v1.2.0` | Mode Local | Authentification |
| :--- | :--- | :--- | :---: | :--- |
| `home_connect` | **Home Connect** (Bosch / Siemens / Neff / Gaggenau) | Lavage, Vaisselle, Cuisson (sonde à cœur), Froid multi-zones, Café, Robots, Air, `/programs/available` | ✅ | OAuth Token |
| `miele` | **Miele** | Lavage, Vaisselle, Cuisson (sonde, plaques, hotte), Froid multi-zones, Café, Robots, `/programs` & `/actions` | ✅ | OAuth Credentials |
| `hon` | **hOn** (Haier / Candy / Hoover) | Lavage, Vaisselle, Cuisson, Froid & Cave multi-zones, Air (PM2.5/PM10/VOC), Robots, Café | ❌ (Cloud) | Identifiants |
| `whirlpool` | **Whirlpool** (KitchenAid / Hotpoint / Maytag) | Lavage (Load & Go), Vaisselle, Cuisson (double cavité + sonde), Froid multi-zones, Air | ❌ (Cloud) | Identifiants |
| `homewhiz` | **HomeWhiz** (Beko / Grundig) | Lavage, Séchage, Vaisselle, Cuisson, Froid (tables officielles Arcelik, AutoDose, énergie) | ✅ | Identifiants |
| `electrolux` | **Electrolux / AEG / Zanussi** | Lavage (AutoDose), Vaisselle, Cuisson (sonde/hotte), Froid multi-zones, Purificateurs Pure A9, Robots | ✅ | Identifiants |
| `connectlife` | **ConnectLife** (Hisense / Gorenje / ASKO) | Lavage, Vaisselle (AutoDose), Cuisson (sonde), Froid & Cave 3 zones, Clim/Déshumidificateurs | ❌ (Cloud) | Identifiants |
| `smartthings` | **Samsung SmartThings** | Lavage, Vaisselle, Cuisson (sonde), Froid multi-composants, Air (PM2.5/AQI), Robots, ShoeDresser | ✅ | OAuth Token |
| `lg_thinq` | **LG ThinQ** | Lavage (WashTower/Styler), Vaisselle, Froid multi-zones, Air (PuriCare PM2.5), Robots, profils dynamiques | ✅ | OAuth Token |
| `liebherr` | **Liebherr SmartDevice** | Froid & Cave à vin (BioFreshPlus, AutoDoor, BottleTimer, DisplayLock, filtres FreshAir/Eau) | ✅ | Local ou Token |
| `cookidoo` | **Thermomix Cookidoo** | TM5/TM6/TM7 (19 modes, Thermomix Sensor sonde à cœur, Thermomix Friend, MyWeek) | ❌ (Cloud) | Identifiants |
| `homeid` | **Philips HomeID** (Versuni) | Purificateurs Condor LAN, Robots HomeRun, Airfryer (sonde), Café Barista/LatteGo, Pet Series | ✅ | Local ou Identifiants |
| `dyson` | **MyDyson** | Purificateurs/Chauffages/Humidificateurs (tact/hact/hmax/fnsp/fdir), Robots 360, WashG1 | ✅ | Local ou Identifiants |
| `dreame` | **Dreamehome** | Robots Aspirateurs/Laveurs (MopExtend, lavage eau chaude, protocoles MIoT, surface m²), Purificateurs | ✅ | Identifiants |
| `roborock` | **Roborock** | Robots Aspirateurs/Laveurs (SmartPlan, FlexiArm, surface m², phases), Lave-linge Zeo | ✅ | Identifiants |
| `irobot` | **iRobot Home** (Roomba / Braava) | Robots Roomba/Combo 10 Max (pmap par pièce, SmartScrub, AutoWash, codes erreur détaillés) | ✅ | Local ou Identifiants |
| `ecovacs` | **ECOVACS HOME** (Deebot / Winbot / AIRBOT) | Robots Deebot OMNI (TruEdge, lavage eau chaude), Winbot, Purificateurs AIRBOT | ❌ (Cloud) | Identifiants |
| `eufy_clean` | **eufy Clean** | Robots X10 Pro Omni / S1 Pro (BoostIQ, pression serpillière, ozone, réservoirs, DPS Tuya complets) | ✅ | Identifiants |
| `narwal` | **Narwal** | Robots Freo X/Z Ultra (DirtSense, EdgeSwing, plinthes, lavage eau chaude, verrou station) | ❌ (Cloud) | Identifiants |

---

## ⚙️ Installation (HACS / Marketplace / Manuel)

### Via HACS (recommandé)
1. Ouvrez **HACS** → **Intégrations**, recherchez **DomoLink Électroménager**, cliquez sur **Télécharger**, puis redémarrez Home Assistant.
2. *(Si le dépôt n'apparaît pas encore dans l'index par défaut)* : ouvrez **HACS** → menu `⋮` → **Dépôts personnalisés**, ajoutez `https://github.com/SocrateMobile/DomoLink-Electromenager` avec la catégorie **Intégration**, puis téléchargez-le.

### Installation manuelle
1. Copiez le dossier `custom_components/domolink_electromenager` dans le répertoire `config/custom_components/` de votre instance Home Assistant.
2. Redémarrez Home Assistant.

---

## 🚀 Configuration multi-marques & multi-produits

1. Allez dans **Paramètres** → **Appareils et services** → **Ajouter une intégration**.
2. Recherchez **DomoLink Électroménager**.
3. Sélectionnez la marque souhaitée, choisissez la région (`eu`, `us`, etc.) et renseignez vos identifiants / jetons ou votre adresse IP locale (`use_local` pour les marques compatibles).
4. Répétez l'opération pour chaque marque ou compte supplémentaire : tous vos appareils remontent automatiquement dans le même panneau latéral **Électroménager**.

### Mode Local vs Cloud
- **Local (`local`)** : communication directe sur le réseau local (ex. Liebherr SmartDevice, Dyson MQTT local, Home Connect local, Roborock/Dreame/iRobot LAN) lorsque `use_local` est activé et les clés locales fournies.
- **Cloud (`cloud_mqtt` / `cloud_ws` / `cloud_rest`)** : connexion temps réel via MQTT/WebSocket ou polling REST selon l'API du constructeur.
- Le badge sur chaque carte du panneau indique en temps réel le mode actif (`Local`, `MQTT`, `WS`, `Cloud`).

---

## 🖥️ Utilisation du panneau DomoLink

Accédez à l'onglet **Électroménager** dans la barre latérale de Home Assistant :
- Basculez à tout moment entre **Par Pièce**, **Par Catégorie** et **Par Marque** (le choix est mémorisé localement).
- Utilisez les pilules **Tous / En cours / Alertes** et la barre de recherche pour filtrer instantanément.
- Cliquez sur une carte pour ouvrir la fenêtre détaillée et piloter l'appareil, consulter la télémétrie avancée, gérer les consommables ou suivre l'énergie.

---

## 🙏 Remerciements & Contributeurs

Merci à la communauté pour ses retours, tests terrain et propositions d'amélioration :
- **Patrick GERARD** — contributions et propositions d'amélioration sur le flux de configuration (`_clean_user_input`, gestion `use_local`/OAuth2 Home Connect, ré-authentification) et diagnostic ConnectLife.
- **[@xez7082](https://github.com/xez7082)** — retours détaillés, captures d'écran et tests sur Dreame, ConnectLife, Home Connect et SmartThings.

