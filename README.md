# Helsinki en direct

Carte 3D des métros, trams, trains de banlieue et ferries de Helsinki.

- À l'ouverture, la page se connecte au flux GPS temps réel de HSL (`wss://mqtt.hsl.fi`) : métros, trams et trains sont affichés à leur vraie position, avec leur vitesse et leur retard.
- Les ferries, les prochains départs en station et le repli sans connexion utilisent les horaires HSL inclus dans `data/network.json` (version publiée par HSL le 12/12/2026, valable jusqu'au 08/02/2027).

## Mettre à jour les horaires

```
curl -o hsl.zip https://infopalvelut.storage.hsldev.com/gtfs/hsl.zip
python3 tools/build_network.py hsl.zip data/network.json
```

Données : HSL / Helsingin seudun liikenne (CC BY 4.0). Fond de carte : Overture Maps Foundation, dont © contributeurs OpenStreetMap (ODbL).
