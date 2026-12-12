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

| Clé (`brand`) | Écosystème / Marques | Catégories principales | Mode Local | Authentification |
| :--- | :--- | :--- | :---: | :--- |
| `home_connect` | **Home Connect** (Bosch / Siemens / Neff / Gaggenau) | Lavage, Vaisselle, Cuisson, Froid, Café | ✅ | OAuth Token |
| `miele` | **Miele** | Lavage, Vaisselle, Cuisson, Froid, Café | ✅ | OAuth Credentials |
| `hon` | **hOn** (Haier / Candy / Hoover) | Lavage, Vaisselle, Cuisson, Froid | ❌ (Cloud) | Identifiants |
| `whirlpool` | **Whirlpool** (KitchenAid / Hotpoint / Maytag) | Lavage, Vaisselle, Cuisson, Froid | ❌ (Cloud) | Identifiants |
| `homewhiz` | **HomeWhiz** (Beko / Grundig) | Lavage, Vaisselle, Cuisson, Froid | ✅ | Identifiants |
| `electrolux` | **Electrolux / AEG / Zanussi** | Lavage, Vaisselle, Cuisson, Air | ✅ | Identifiants |
| `connectlife` | **ConnectLife** (Hisense / Gorenje / ASKO) | Lavage, Vaisselle, Cuisson, Froid | ❌ (Cloud) | Identifiants |
| `smartthings` | **Samsung SmartThings** | Lavage, Vaisselle, Cuisson, Froid, Robots | ✅ | OAuth Token |
| `lg_thinq` | **LG ThinQ** | Lavage, Vaisselle, Froid, Air | ✅ | OAuth Token |
| `liebherr` | **Liebherr SmartDevice** | Froid & Cave à vin | ✅ | Local ou Token |
| `cookidoo` | **Thermomix Cookidoo** | Cuisson & Cuisine | ❌ (Cloud) | Identifiants |
| `homeid` | **Philips HomeID** (Versuni) | Café, Cuisson (Airfryer), Traitement de l'air | ✅ | Local ou Identifiants |
| `dyson` | **MyDyson** | Traitement de l'air, Aspirateurs | ✅ | Local ou Identifiants |
| `dreame` | **Dreamehome** | Robots Aspirateurs | ✅ | Identifiants |
| `roborock` | **Roborock** | Robots Aspirateurs | ✅ | Identifiants |
| `irobot` | **iRobot Home** (Roomba / Braava) | Robots Aspirateurs | ✅ | Local ou Identifiants |
| `ecovacs` | **ECOVACS HOME** (Deebot / Winbot) | Robots Aspirateurs | ❌ (Cloud) | Identifiants |
| `eufy_clean` | **eufy Clean** | Robots Aspirateurs | ✅ | Identifiants |
| `narwal` | **Narwal** | Robots Aspirateurs | ❌ (Cloud) | Identifiants |

---

## ⚙️ Installation (HACS / Marketplace / Manuel)

### Via HACS (recommandé)
1. Ouvrez **HACS** → **Intégrations** → menu `⋮` → **Dépôts personnalisés**.
2. Ajoutez l'URL de ce dépôt avec la catégorie **Intégration**.
3. Recherchez **DomoLink Électroménager**, cliquez sur **Télécharger**, puis redémarrez Home Assistant.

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
