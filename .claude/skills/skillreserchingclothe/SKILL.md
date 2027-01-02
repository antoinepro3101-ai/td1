---
name: skillreserchingclothe
description: Cherche un vêtement d'occasion au meilleur prix sur les sites de revente entre particuliers (Vinted et Kleinanzeigen, avec des liens prêts pour Leboncoin, eBay, Vestiaire Collective, Grailed, Depop et Wallapop), filtre par taille, prix et vendeur, puis contrôle les photos pour écarter les contrefaçons. À utiliser quand l'utilisateur veut trouver une pièce de marque ou de collection d'occasion, comparer des annonces ou savoir si une annonce est authentique.
---

# Recherche de vêtements d'occasion

But : donner une courte liste d'annonces encore en ligne, à la bonne taille, au meilleur prix, et dont les photos ont été réellement regardées.

`SCRIPT` désigne `scripts/recherche.py`, dans le dossier de ce skill. Python 3.9 ou plus suffit ; la commande `photos` demande aussi Pillow.

## 1. Cadrer

Il faut la marque ou la collaboration, le type de pièce, la taille et le budget maximum. Demander seulement ce qui manque et change la recherche, en une fois. Sans budget, prendre 300 € et le dire.

## 2. Chercher tous les modèles

Dresser la liste des modèles connus de la marque (20 à 30 pour une recherche large) et passer une `--requete` par modèle, plus les mots génériques : veste, doudoune, polaire.

```bash
python3 SCRIPT chercher \
  --requete "supreme north face nuptse" --requete "supreme north face parka" \
  --mots "supreme" --mots "north|tnf" \
  --exclure tee t-shirt hoodie sweat pant short bob \
  --taille M L --prix-min 60 --prix-max 260 \
  --max-details 200 --sortie resultats.json
```

- `--mots` : chaque option est obligatoire ; `|` sépare des variantes. Les accents sont ignorés.
- `--exclure` : écarte les titres contenant un mot qui commence ainsi.
- `--marque-vinted` : parcourt aussi toute la marque (764525 pour Supreme x The North Face).
- `--pages` : nombre de pages par recherche.
- Par défaut, un vendeur Vinted doit avoir 15 avis et 4,6/5, et l'annonce 5 photos.

Une recherche large prend quelques minutes : la lancer en arrière-plan. La progression s'affiche sur la sortie d'erreur.

Lire le bilan : si `non_examinees` n'est pas à zéro, augmenter `--max-details`. Si une recherche ne lit aucun résultat alors que le site en affiche, la page a changé : le dire, ne pas conclure qu'il n'y a rien.

## 3. Regarder les photos

```bash
python3 SCRIPT photos 5815270612 7621684756 --dossier planches
```

Ouvrir chaque planche avec l'outil de lecture d'images. Ne jamais recommander une annonce sans avoir vu ses photos. Commencer par les moins chères et s'arrêter quand la liste est assez fournie, en disant combien ont été regardées.

Pour Kleinanzeigen, ouvrir l'annonce : le script n'y lit ni le vendeur ni les photos.

**Signes de contrefaçon**
- Deux étiquettes qui se contredisent : taille, pays de fabrication, matière.
- Taille de l'étiquette différente de celle de l'annonce.
- Fautes sur une étiquette **nette**. Une étiquette floue ne prouve rien.
- Prix très en dessous de la cote, surtout pour une pièce rare.
- Coloris, motif ou patch différent de la version officielle.
- Photos du site officiel sans photo réelle, étiquettes cachées.

**Signes rassurants**
- Étiquette de saison ou de référence qui correspond au modèle.
- Hologramme ou QR code visible, étiquettes de composition lisibles.
- Facture, vendeur bien noté avec beaucoup d'avis.

Un seul signe rassurant ne suffit pas : les copies reprennent aussi les hologrammes.

## 4. Répondre

Tableau du meilleur choix au moins bon : pièce avec lien, taille, prix, prix avec frais, vendeur, ce que montrent les photos. Ensuite, les pièges repérés et les limites de la recherche.

- Écrire « semble authentique », jamais « garanti » : des photos ne suffisent pas.
- Signaler les annonces anciennes (`ajoutee`) : le vendeur peut ne plus répondre.
- Conseiller de payer par le site et de faire authentifier les pièces chères.
- Donner les `liens_manuels` pour les sites que le script n'interroge pas.

## Limites à respecter

- Leboncoin, eBay, Grailed et Depop refusent les robots. Ne pas contourner un blocage (faux navigateur, proxy, captcha) : donner le lien.
- Si un site répond 403 ou 429, le script arrête de l'interroger. Ne pas relancer en boucle.
- Ne jamais se connecter, écrire à un vendeur, réserver ou payer à la place de l'utilisateur.
- Ne pas enregistrer le nom ni le portrait des vendeurs.
