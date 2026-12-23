# Dossier de relecture experte — LVTShift-FR

*Version de travail du 23 décembre 2026, pour une relecture espérée en janvier 2027. Temps de lecture : dix minutes. Le détail est dans [`METHODOLOGIE.md`](../METHODOLOGIE.md).*

## Ce que nous vous demandons

Nous cherchons les erreurs qui changeraient une conclusion, pas une validation. Six choix portent l'essentiel des résultats (section 3). Pour chacun : est-il défendable, existe-t-il une meilleure source, et dans quel sens se trompe-t-il probablement ?

Si vous n'avez qu'une heure, regardez les choix 1 et 2.

## 1. Ce que fait le modèle

Il remplace, dans chaque commune, la taxe foncière sur le bâti, et celle sur le non-bâti hors terres agricoles, par une taxe sur la seule valeur du sol. Le produit reste le même dans chaque commune. Il calcule ensuite qui paierait plus et qui paierait moins, parcelle par parcelle, à partir de données ouvertes uniquement. Seuls des agrégats sont publiés.

1. **Valeur des biens** : prix au m² tirés des ventes (DVF 2021–2025).
2. **Valeur du bâti** : coût de reconstruction, déprécié selon l'âge.
3. **Valeur du sol** : la différence entre les deux, totalisée par quartier (IRIS), puis répartie entre les parcelles selon leur surface et la densité que permet la zone.
4. **Taxe actuelle** : reconstituée à partir du produit réel de chaque commune (REI 2025), puisque les bases de chaque parcelle ne sont pas ouvertes.
5. **Comparaison** entre la taxe actuelle et la nouvelle.

Le panel compte 23 territoires, soit 221 communes. Le modèle est statique : il ne simule ni la baisse du prix des terrains, ni la réaction des propriétaires.

## 2. Ce que nous affirmons, et avec quelle solidité

Chaque résultat est calculé sous deux hypothèses sur la taxe actuelle (choix 1).

| Résultat | Cas central | Variante locale | Solidité |
|---|---|---|---|
| Le grand immeuble type (5 logements ou plus) paie moins | 22 territoires sur 22 | 22 sur 22 | Forte |
| Le cinquième le plus modeste s'en sort mieux que le plus aisé | 15 sur 17 | 15 sur 17 | Bonne pour le classement ; voir le choix 5 pour la définition |
| La maison type paie plus | 16 sur 23 | 18 sur 23 | Moyenne : dépend du choix 3 |
| L'impôt total du cinquième le plus modeste baisse | 13 sur 17 | 10 sur 17 | Fragile : dépend du choix 1 |

Les deux exceptions au classement sont Villeurbanne et Bourg-en-Bresse. Brest n'est compté qu'une fois. Lille, Montreuil et Villeurbanne figurent aussi dans leur couronne : les 17 territoires ne sont donc pas indépendants.

## 3. Les six choix qui portent les résultats

### Choix 1. La part des entreprises dans la taxe actuelle

- **Ce que nous faisons.** La part des locaux professionnels est un indicateur tiré de la CFE, multiplié par un facteur national unique de 2,5. L'indicateur brut ne retrouve qu'environ 40 % de la base nationale (8,6 % contre 22 % selon la Cour des comptes).
- **La variante.** Une part propre à chaque commune, déduite de la taxe d'habitation de 2017.
- **L'enjeu.** Pour le cinquième le plus modeste, Paris passe de −25,3 % à −15,2 %, Lyon de −17,1 % à −6,5 % et Lille de −2,7 % à +13,1 %.
- **Question.** Laquelle des deux devrait être le cas central ?

### Choix 2. Le coût du bâti, donc la valeur du sol

- **Ce que nous faisons.** Le sol est un reste : toute erreur sur le bâti s'y reporte.
- **L'enjeu.** Un coût du bâti de ±20 % déplace la part du sol à Lyon de 52 à 68 %, et à Paris de 70 à 80 %. Parmi les territoires, seul le signe du cinquième le plus modeste de Villeurbanne en dépend.
- **Points faibles.** Le passage de la surface habitable à la surface brute (±0,05 déplace la valeur du bâti d'environ 7 %) est le maillon le moins sourcé. Les coûts sont calés sur des sources publiques pour Paris, Lyon et leurs couronnes. Ailleurs, ce sont encore des valeurs pilotes ; une proposition sourcée est prête pour les dix territoires ajoutés en décembre.
- **Question.** Le coût du logement social neuf est-il un bon indicateur du parc privé ancien ?

### Choix 3. Le partage du sol entre parcelles d'un même quartier

- **Ce que nous faisons.** Le poids d'une parcelle est sa surface multipliée par la racine carrée de la densité de sa zone. Au-delà de deux fois la parcelle médiane, le jardin d'une maison compte pour un quart, jusqu'à 5 000 m².
- **Points faibles.** La racine carrée est empruntée à des pratiques étrangères, pas estimée en France. La densité permise est approchée par la densité réalisée, faute de règles de PLU lisibles par machine. Rien de cela ne se vérifie directement sur des ventes.
- **L'enjeu.** Ce choix pèse surtout sur les maisons et les petits immeubles, peu sur les groupes de revenu.
- **Question.** Connaissez-vous des ventes de terrains, ou des bilans d'aménageurs, qui permettraient d'estimer ces paramètres ?

### Choix 4. Des valeurs locatives aux valeurs de marché

- **Ce que nous faisons.** La taxe actuelle suit des loyers théoriques, la nouvelle des prix. Nous supposons que les loyers augmentent moins vite que les prix, avec une élasticité de 0,8.
- **Point faible.** Une seule mesure française trouvée (Chapelle et Eyméoud, 2022), et elle compare des communes entre elles, pas des quartiers.
- **Question.** Cette valeur vaut-elle à l'intérieur d'une commune ?

### Choix 5. Ce que veut dire « le cinquième le plus modeste »

- **Ce que nous faisons.** Les parcelles d'une commune sont classées selon le revenu médian de leur quartier (Filosofi 2021), puis coupées en cinq groupes. Les logements sociaux sont à part.
- **Points faibles.** Ce ne sont donc ni des ménages classés selon leur propre revenu, ni les deux premiers déciles nationaux. Le groupe rassemble de 12 % (Villeurbanne) à 33 % (Sète) des logements. Il peut contenir des ménages aisés, et des ménages modestes se trouvent dans les autres groupes.
- **Question.** Faut-il classer les logements plutôt que les parcelles ? Et quelle formulation est honnête pour le grand public ?

### Choix 6. Qui supporte la taxe

- **Ce que nous faisons.** Le résultat décrit l'impôt dû par le propriétaire du logement. Il ne dit rien de ce qui passerait dans les loyers.
- **Point faible.** La taxe actuelle est déjà en partie dans les prix observés. Le modèle n'en corrige pas l'effet.
- **Question.** Cette limite suffit-elle à interdire de parler de « ménages » modestes ou aisés dans les titres ?

## 4. Les limites que nous connaissons déjà

- **Petites communes.** Équennes-Éramecourt repose sur 8 ventes, Marboz sur 141, Gimont sur 259. Aucune décomposition par revenu n'y est publiée.
- **Année fiscale.** Bourg-en-Bresse et Marboz utilisent les recettes de 2024, celles de 2025 n'étant pas publiées.
- **Bâtiments non résidentiels.** Leurs coûts viennent d'un seul guide commercial, à ±25 %.
- **Grandes parcelles bâties.** Leur surface est plafonnée, pas celle des terrains nus.
- **Alsace-Moselle et Mayotte** sont absentes des données de ventes.

La liste complète est à la section 6 de la méthodologie.

## 5. Refaire les calculs

- **Code.** Dépôt public `alles-delenda-est/LVTShift`, dossier `lvtshift-fr`. L'installation est décrite dans `GUIDE.fr.md`.
- **Une commune.** `python run_commune.py villeurbanne`. Sans données déjà téléchargées, le programme prend la version du jour des sources publiques.
- **Tests.** `python test_units.py`, `python test_synthetic.py`, puis `pytest`.

**Ce que nous avons vérifié le 23 décembre 2026 :**

| Territoires | Vérification | Résultat |
|---|---|---|
| Couronnes de Paris et de Lyon (179 communes) | Fichiers publiés reconstruits depuis les calculs conservés | Chiffres identiques |
| Quinze communes de la couronne lyonnaise | Calcul refait | Identique à la parcelle près |
| Dix territoires ajoutés en décembre | Fichiers publiés reconstruits | Chiffres identiques |
| Onze communes d'origine | Calcul refait avec notre copie des données ; la copie de novembre n'a pas été conservée | Aucun signe ne change ; écart maximal de 1,7 point pour un groupe de revenu (Roubaix) et de 3,8 points pour une catégorie de biens hors terrains nus (Villeurbanne) |

Les résultats par parcelle ne sont pas publiés.
