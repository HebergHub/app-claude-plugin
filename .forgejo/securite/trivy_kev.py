#!/usr/bin/env python3
"""Décide si un rapport Trivy (JSON) bloque la CI.

Bloque toute vulnérabilité qui a un correctif publié (FixedVersion non vide) et qui est :
  - de gravité CRITICAL, ou
  - au catalogue CISA KEV (exploitée activement).
Le reste est affiché sans bloquer. Les exceptions passent par `.trivyignore` (lu par Trivy, avec `exp:AAAA-MM-JJ`).

Source : HebergHub/infra, `.forgejo/securite/`. Copié tel quel dans les autres dépôts par
`scripts/forges/poser-securite.sh` : ne pas le modifier ailleurs.

Usage : trivy_kev.py RAPPORT.json [--kev FICHIER_KEV.json]
Codes de sortie : 0 rien de bloquant, 1 blocage, 2 catalogue KEV illisible (statut inconnu, jamais « rien à signaler »).
"""
import argparse
import json
import sys
import urllib.request

KEV_URLS = (
    "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json",
    "https://raw.githubusercontent.com/cisagov/kev-data/main/known_exploited_vulnerabilities.json",
)


def charger_kev(chemin=None):
    """Ensemble des CVE du catalogue KEV, ou None si aucune source n'a pu être lue."""
    if chemin:
        with open(chemin, encoding="utf-8") as f:
            return {v["cveID"] for v in json.load(f)["vulnerabilities"]}
    for url in KEV_URLS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "hh-ci-securite"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return {v["cveID"] for v in json.load(r)["vulnerabilities"]}
        except Exception as e:  # noqa: BLE001 : on essaie la source suivante
            print(f"KEV : {url} illisible ({e.__class__.__name__})", file=sys.stderr)
    return None


def constats(rapport):
    """Une entrée par (cible, paquet, vulnérabilité)."""
    for res in rapport.get("Results") or []:
        for v in res.get("Vulnerabilities") or []:
            yield {
                "cible": res.get("Target", "?"),
                "id": v.get("VulnerabilityID", "?"),
                "paquet": v.get("PkgName", "?"),
                "version": v.get("InstalledVersion", "?"),
                "corrige": v.get("FixedVersion") or "",
                "gravite": v.get("Severity", "UNKNOWN"),
            }


def bloquant(c, kev):
    return bool(c["corrige"]) and (c["gravite"] == "CRITICAL" or c["id"] in kev)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("rapport")
    p.add_argument("--kev", help="catalogue KEV local (essais)")
    a = p.parse_args(argv)

    with open(a.rapport, encoding="utf-8") as f:
        rapport = json.load(f)
    kev = charger_kev(a.kev)
    if kev is None:
        print("::error::catalogue CISA KEV illisible : statut inconnu, la CI échoue plutôt que de conclure à l'absence de risque")
        return 2

    tous = list(constats(rapport))
    bloq = [c for c in tous if bloquant(c, kev)]
    autres = len(tous) - len(bloq)
    for c in sorted(bloq, key=lambda c: (c["id"] not in kev, c["cible"], c["paquet"])):
        marque = "KEV" if c["id"] in kev else c["gravite"]
        print(f"BLOQUANT [{marque}] {c['id']} {c['paquet']} {c['version']} -> {c['corrige']} ({c['cible']})")
    print(f"Trivy : {len(tous)} vulnérabilité(s), {len(bloq)} bloquante(s) (KEV ou critique corrigée), {autres} signalée(s) sans blocage.")
    return 1 if bloq else 0


if __name__ == "__main__":
    sys.exit(main())
