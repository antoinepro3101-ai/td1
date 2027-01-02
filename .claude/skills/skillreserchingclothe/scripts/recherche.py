#!/usr/bin/env python3
"""Cherche des vêtements d'occasion, filtre les annonces et prépare le contrôle des photos.

Sites interrogés : Vinted et Kleinanzeigen. Bibliothèque standard uniquement,
sauf la planche de photos (commande « photos »), qui demande Pillow.
"""
import argparse
import html
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote, urlsplit

AGENT = "Mozilla/5.0 (compatible; recherche-vetements/1.0)"
PAUSE = 0.8
LIENS = {
    "Leboncoin": "https://www.leboncoin.fr/recherche?text={q}&sort=price&order=asc",
    "eBay": "https://www.ebay.fr/sch/i.html?_nkw={q}&_sop=15",
    "Vestiaire Collective": "https://fr.vestiairecollective.com/search/?q={q}",
    "Grailed": "https://www.grailed.com/shop?query={q}",
    "Depop": "https://www.depop.com/search/?q={q}&sort=priceAscending",
    "Wallapop": "https://es.wallapop.com/search?keywords={q}&order_by=price_low_to_high",
}


class SiteBloque(Exception):
    """Le site refuse la requête : on s'arrête, on ne contourne pas."""


def lire(url, binaire=False):
    requete = urllib.request.Request(
        url, headers={"User-Agent": AGENT, "Accept-Language": "fr-FR,fr;q=0.9"}
    )
    for essai in (1, 2):
        try:
            with urllib.request.urlopen(requete, timeout=40) as reponse:
                donnees = reponse.read()
            time.sleep(PAUSE)
            return donnees if binaire else donnees.decode("utf-8", "ignore")
        except urllib.error.HTTPError as err:
            if err.code in (401, 403, 429):
                raise SiteBloque(f"{urlsplit(url).netloc} refuse l'accès ({err.code})") from err
            if err.code < 500 or essai == 2:
                raise
        except (urllib.error.URLError, TimeoutError):
            if essai == 2:
                raise
        time.sleep(3)


def simple(texte):
    """Minuscules sans accents, pour comparer « Suprême » et « supreme »."""
    texte = unicodedata.normalize("NFD", texte.lower())
    return "".join(c for c in texte if unicodedata.category(c) != "Mn")


def contient(texte, mots):
    texte = simple(texte)
    return any(re.search(r"(?<!\w)" + re.escape(simple(m)), texte) for m in mots)


def taille_ok(taille, voulues):
    """« L / 40 / 12 » correspond à L ; « XL » non."""
    morceaux = {m.strip().upper() for m in taille.split("/")}
    return bool(morceaux & {v.strip().upper() for v in voulues})


def chercher_vinted(requete, prix_min, prix_max, pages, marque=None):
    trouvees = {}
    for page in range(1, pages + 1):
        url = (
            "https://www.vinted.fr/catalog?currency=EUR&order=price_low_to_high"
            f"&price_from={prix_min}&price_to={prix_max}&page={page}"
        )
        if requete:
            url += "&search_text=" + quote(requete)
        if marque:
            url += f"&brand_ids[]={marque}"
        # Les données sont du JSON échappé dans la page.
        texte = lire(url).replace('\\"', '"')
        nouvelles = 0
        for bloc in texte.split('"productItem":{')[1:]:
            ident = re.match(r'"id":(\d+)', bloc)
            prix = re.search(r'"price":\{"amount":"([\d.]+)"', bloc)
            total = re.search(r'"totalItemPrice":\{"amount":"([\d.]+)"', bloc)
            titre = re.search(r'"title":"(.*?)","url"', bloc)
            detail = re.search(r'"accessibilityLabel":"(.*?)","badge"', bloc)
            if not (ident and prix and titre):
                continue
            etiquette = detail[1] if detail else ""
            taille = re.search(r"taille: (.+?), [\d.]+ ?€", etiquette)
            etat = re.search(r"état: ([^,]+)", etiquette)
            marque_lue = re.search(r"marque: (.+?), état:", etiquette)
            if ident[1] not in trouvees:
                nouvelles += 1
            trouvees[ident[1]] = {
                "site": "vinted",
                "id": ident[1],
                "url": f"https://www.vinted.fr/items/{ident[1]}",
                "titre": titre[1].replace("\\\\", "\\").strip(),
                "marque": marque_lue[1] if marque_lue else "",
                "taille": taille[1] if taille else "",
                "etat": etat[1] if etat else "",
                "prix": float(prix[1]),
                "prix_total": float(total[1]) if total else None,
            }
        if not nouvelles:
            break
    return trouvees


def detail_vinted(annonce):
    texte = lire(annonce["url"]).replace('\\"', '"')

    def champ(motif):
        m = re.search(motif, texte)
        return m[1] if m else None

    avis = champ(r'"feedback_count":(\d+)')
    note = champ(r'"feedback_reputation":([\d.]+)')
    prix = champ(r'"price":([\d.]+),"availability"')
    description = champ(r'"description":"(.*?)","')
    photos = re.findall(r'"(https://images\d*\.vinted\.net/[^"]+?/f800/[^"]+)"', texte)
    # « photos » contient aussi le portrait du vendeur : on ne garde que les photos de l'annonce.
    debut = texte.find('"photos":[')
    if debut >= 0:
        morceau = texte[debut : texte.find('"can_buy"', debut)]
        propres = re.findall(r'"(https://images\d*\.vinted\.net/[^"]+?/f800/[^"]+)"', morceau)
        photos = propres or photos
    annonce.update(
        disponible=champ(r'"can_buy":(true|false)') == "true",
        vendeur_avis=int(avis) if avis else 0,
        vendeur_note=round(float(note) * 5, 1) if note else 0.0,
        ajoutee=champ(r'"code":"upload_date","data":\{"title":"[^"]*","value":"([^"]*)"'),
        description=re.sub(r"(\\+n|\s)+", " ", description or "")[:500],
        photos=list(dict.fromkeys(photos)),
    )
    if prix:
        annonce["prix"] = float(prix)


def chercher_kleinanzeigen(requete, prix_min, prix_max, pages):
    trouvees = {}
    mots = quote(re.sub(r"\s+", "-", requete.strip()))
    for page in range(1, pages + 1):
        suite = f"seite:{page}/" if page > 1 else ""
        texte = lire(f"https://www.kleinanzeigen.de/s-{suite}{mots}/k0")
        nouvelles = 0
        for bloc in re.findall(r"<article.*?</article>", texte, re.S):
            ident = re.search(r'data-adid="(\d+)"', bloc)
            lien = re.search(r'data-href="([^"]+)"', bloc)
            titre = re.search(r'"title":"((?:[^"\\]|\\.)*)"', bloc)
            propre = re.sub(r"<(svg|script).*?</\1>", "", bloc, flags=re.S)
            lignes = [html.unescape(x).strip() for x in re.sub(r"<[^>]+>", "\n", propre).split("\n")]
            lignes = [x for x in lignes if x]
            prix = next((x for x in lignes if re.fullmatch(r"[\d.]+ €( VB)?", x)), None)
            if not (ident and lien and titre and prix):
                continue
            montant = float(re.match(r"[\d.]+", prix)[0].replace(".", ""))
            if not prix_min <= montant <= prix_max:
                continue
            taille = next((x for x in lignes if re.fullmatch(r"(X{0,4}[SL]|M|\d{2})", x)), "")
            if ident[1] not in trouvees:
                nouvelles += 1
            trouvees[ident[1]] = {
                "site": "kleinanzeigen",
                "id": ident[1],
                "url": "https://www.kleinanzeigen.de" + lien[1],
                "titre": json.loads(f'"{titre[1]}"'),
                "marque": "",
                "taille": taille,
                "etat": "négociable" if "VB" in prix else "",
                "prix": montant,
                "prix_total": None,
            }
        if not nouvelles:
            break
    return trouvees


def commande_chercher(a):
    annonces, problemes = {}, []
    recherches = [("vinted", r) for r in a.requete] if "vinted" in a.sites else []
    if "vinted" in a.sites and a.marque_vinted:
        recherches.append(("vinted", None))
    if "kleinanzeigen" in a.sites:
        recherches += [("kleinanzeigen", r) for r in a.requete]
    bloques = set()
    for site, requete in recherches:
        if site in bloques:
            continue
        print(f"… {site} : {requete or 'toute la marque'}", file=sys.stderr)
        try:
            if site == "vinted":
                lot = chercher_vinted(requete, a.prix_min, a.prix_max, a.pages,
                                      None if requete else a.marque_vinted)
            else:
                lot = chercher_kleinanzeigen(requete, a.prix_min, a.prix_max, a.pages)
        except SiteBloque as err:
            bloques.add(site)
            problemes.append(str(err))
            continue
        except OSError as err:
            problemes.append(f"{site} « {requete} » : {err}")
            continue
        if not lot:
            problemes.append(f"{site} « {requete or 'marque'} » : aucun résultat lu")
        annonces.update({f"{site}:{i}": x for i, x in lot.items()})

    def garder(x):
        texte = f"{x['titre']} {x['marque']}"
        if not all(contient(texte, m.split("|")) for m in a.mots):
            return False
        if a.exclure and contient(x["titre"], a.exclure):
            return False
        if a.taille:
            # Une taille absente est gardée et signalée : elle se vérifie sur l'annonce.
            return not x["taille"] or taille_ok(x["taille"], a.taille)
        return True

    retenues = sorted(filter(garder, annonces.values()), key=lambda x: x["prix"])
    bilan = {"lues": len(annonces), "apres_filtres": len(retenues), "detaillees": 0,
             "vendeur_ou_photos_insuffisants": 0, "indisponibles": 0}
    finales = [x for x in retenues if x["site"] != "vinted"]
    for x in finales:
        x["a_verifier"] = "vendeur et photos à regarder sur l'annonce"
    a_lire = [x for x in retenues if x["site"] == "vinted"][: a.max_details]

    def completer(x):
        if "vinted" in bloques:
            return None
        try:
            detail_vinted(x)
            return x
        except SiteBloque as err:
            if "vinted" not in bloques:
                bloques.add("vinted")
                problemes.append(str(err))
        except OSError as err:
            problemes.append(f"{x['url']} : {err}")
        return None

    # Deux à la fois : à quatre, Vinted répond 429 au bout d’une centaine d’annonces.
    with ThreadPoolExecutor(max_workers=2) as groupe:
        for n, x in enumerate(groupe.map(completer, a_lire), 1):
            if n % 20 == 0:
                print(f"… annonces examinées : {n}/{len(a_lire)}", file=sys.stderr)
            if x is None:
                continue
            bilan["detaillees"] += 1
            if not x["disponible"]:
                bilan["indisponibles"] += 1
            elif (x["vendeur_avis"] < a.avis_min or x["vendeur_note"] < a.note_min
                  or len(x["photos"]) < a.photos_min):
                bilan["vendeur_ou_photos_insuffisants"] += 1
            else:
                finales.append(x)
    vinted_retenues = sum(x["site"] == "vinted" for x in retenues)
    bilan["non_examinees"] = vinted_retenues - bilan["detaillees"]
    finales.sort(key=lambda x: x["prix"])

    requete = quote(a.requete[0])
    resultat = {"bilan": bilan, "problemes": problemes, "annonces": finales,
                "liens_manuels": {n: u.format(q=requete) for n, u in LIENS.items()}}
    Path(a.sortie).write_text(json.dumps(resultat, ensure_ascii=False, indent=1), encoding="utf-8")
    for x in finales:
        total = f" ({x['prix_total']:.2f} avec frais)" if x["prix_total"] else ""
        vendeur = (f"{x['vendeur_note']}/5 sur {x['vendeur_avis']} avis, {len(x['photos'])} photos, "
                   f"ajoutée : {x['ajoutee']}" if x["site"] == "vinted" else x["a_verifier"])
        print(f"{x['prix']:.0f} €{total} | {x['taille'] or 'taille ?'} | {x['titre'][:70]} | {vendeur} | {x['url']}")
    print("\nBilan :", json.dumps(bilan, ensure_ascii=False))
    for p in problemes:
        print("Problème :", p)
    print("\nÀ ouvrir soi-même :")
    for nom, lien in resultat["liens_manuels"].items():
        print(f"  {nom} : {lien}")
    return 0 if annonces else 1


def commande_photos(a):
    try:
        from PIL import Image
    except ImportError:
        sys.exit("Pillow manque : python3 -m pip install pillow")
    from io import BytesIO

    dossier = Path(a.dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    code = 0
    for brut in a.annonce:
        m = re.search(r"(?:vinted\.[a-z.]+/items/)?(\d{6,})", brut)
        if not m:
            print(f"Annonce Vinted non reconnue : {brut}")
            code = 1
            continue
        x = {"url": f"https://www.vinted.fr/items/{m[1]}"}
        try:
            detail_vinted(x)
        except (SiteBloque, OSError) as err:
            print(f"{x['url']} : {err}")
            code = 1
            continue
        images = []
        for url in x["photos"][:15]:
            try:
                images.append(Image.open(BytesIO(lire(url, binaire=True))).convert("RGB"))
            except (SiteBloque, OSError) as err:
                print(f"Photo illisible : {err}")
        if not images:
            print(f"{x['url']} : aucune photo")
            code = 1
            continue
        colonnes, large, haut = 4, 480, 640
        planche = Image.new("RGB", (colonnes * large, -(-len(images) // colonnes) * haut))
        for i, image in enumerate(images):
            image.thumbnail((large, haut))
            planche.paste(image, (i % colonnes * large, i // colonnes * haut))
        fichier = dossier / f"{m[1]}.jpg"
        planche.save(fichier, quality=90)
        print(f"{fichier} | {len(images)} photos | {x['description'][:200]}")
    return code


def main():
    p = argparse.ArgumentParser(description=__doc__)
    s = p.add_subparsers(dest="commande", required=True)
    c = s.add_parser("chercher", help="chercher et filtrer les annonces")
    c.add_argument("--requete", action="append", required=True, help="répéter : une par modèle")
    c.add_argument("--marque-vinted", help="numéro de marque Vinted, pour parcourir toute la marque")
    c.add_argument("--mots", action="append", default=[],
                   help="mot obligatoire dans le titre ou la marque ; variantes séparées par |")
    c.add_argument("--exclure", nargs="*", default=[], help="débuts de mots à écarter du titre")
    c.add_argument("--taille", nargs="*", default=[], help="ex. M L")
    c.add_argument("--prix-min", type=int, default=0)
    c.add_argument("--prix-max", type=int, default=300)
    c.add_argument("--pages", type=int, default=1)
    c.add_argument("--sites", nargs="*", default=["vinted", "kleinanzeigen"],
                   choices=["vinted", "kleinanzeigen"])
    c.add_argument("--avis-min", type=int, default=15)
    c.add_argument("--note-min", type=float, default=4.6)
    c.add_argument("--photos-min", type=int, default=5)
    c.add_argument("--max-details", type=int, default=60)
    c.add_argument("--sortie", default="resultats.json")
    c.set_defaults(action=commande_chercher)
    f = s.add_parser("photos", help="planche des photos d'annonces Vinted")
    f.add_argument("annonce", nargs="+", help="numéro ou lien Vinted")
    f.add_argument("--dossier", default="planches")
    f.set_defaults(action=commande_photos)
    a = p.parse_args()
    sys.exit(a.action(a))


if __name__ == "__main__":
    main()
