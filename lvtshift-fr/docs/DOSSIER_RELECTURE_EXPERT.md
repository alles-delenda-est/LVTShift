# Dossier de relecture experte — LVTShift-FR

*Version de travail du 25 décembre 2026, pour une relecture espérée en janvier 2027. Temps de lecture : dix minutes. Le détail est dans [`METHODOLOGIE.md`](../METHODOLOGIE.md).*

## Ce que nous vous demandons

Nous cherchons les erreurs qui changeraient une conclusion, pas une validation. Cinq choix portent l'essentiel des résultats (section 3). Pour chacun : est-il défendable, existe-t-il une meilleure source, et dans quel sens se trompe-t-il probablement ?

Si vous n'avez qu'une heure, regardez les choix 1 et 2.

## 1. Ce que fait le modèle

Il remplace, dans chaque commune, la taxe foncière sur le bâti, et celle sur le non-bâti hors terres agricoles, par une taxe sur la seule valeur du sol. Le produit reste le même dans chaque commune. Il calcule ensuite qui paierait plus et qui paierait moins, parcelle par parcelle, à partir de données ouvertes uniquement. Seuls des agrégats sont publiés.

1. **Valeur des biens** : prix au m² tirés des ventes (DVF 2021–2025).
2. **Valeur du bâti** : coût de reconstruction, déprécié selon l'âge (année de construction des Fichiers fonciers, publiée par la BDNB).
3. **Valeur du sol** : la différence entre les deux, totalisée par quartier (IRIS), puis répartie entre les parcelles selon leur surface et la densité que permet la zone.
4. **Taxe actuelle** : reconstituée à partir du produit réel de chaque commune (REI 2025), puisque les bases de chaque parcelle ne sont pas ouvertes. À l'intérieur de chaque groupe (logements, locaux professionnels, industrie), elle est répartie selon la seule surface de plancher.
5. **Comparaison** entre la taxe actuelle et la nouvelle.

La réforme simulée met aussi fin aux exonérations et abattements du logement social ; l'effet sur les bailleurs est présenté à part.

Le panel compte 23 territoires, soit 221 communes. Le modèle est statique : il ne simule ni la baisse du prix des terrains, ni la réaction des propriétaires.

## 2. Ce que nous affirmons, et avec quelle solidité

Chaque résultat est calculé sous deux hypothèses sur la taxe actuelle (choix 1).

| Résultat | Cas central | Variante locale | Solidité |
|---|---|---|---|
| Le grand immeuble type (5 logements ou plus) paie moins | 22 territoires sur 22 | 22 sur 22 | Forte |
| Les logements des quartiers les plus modestes s'en sortent mieux que ceux des plus aisés | 15 sur 17 | 15 sur 17 | Bonne pour le classement ; voir le choix 4 pour la définition |
| La maison type paie plus | 17 sur 23 | 19 sur 23 | Moyenne : dépend du choix 3 |
| L'impôt total des logements des quartiers les plus modestes baisse | 15 sur 17 | 12 sur 17 | Fragile : dépend du choix 1 |

Les deux exceptions au classement sont Villeurbanne et Bourg-en-Bresse. Brest n'est compté qu'une fois. Lille, Montreuil et Villeurbanne figurent aussi dans leur couronne : les 17 territoires ne sont donc pas indépendants.

## 3. Les cinq choix qui portent les résultats

### Choix 1. La part des entreprises dans la taxe actuelle

- **Ce que nous faisons.** La part des locaux professionnels est un indicateur tiré de la CFE, multiplié par un facteur national unique de 2,5. L'indicateur brut ne retrouve qu'environ 40 % de la base nationale (8,6 % contre 22 % selon la Cour des comptes).
- **La variante.** Une part propre à chaque commune, déduite de la taxe d'habitation de 2017.
- **L'enjeu.** Pour les quartiers les plus modestes, Paris passe de −25,8 % à −15,7 %, Lyon de −21,7 % à −11,7 % et Lille de −10,1 % à +4,5 %.
- **Un cas où ce facteur échoue.** À Englos (couronne lilloise), il porterait la part des locaux professionnels à 131 % de la base. Le modèle rejette ce chiffre et y répartit la taxe à la seule surface. Les 220 autres communes sont calées.
- **Le second point faible.** À surface égale, deux logements d'une même commune paient aujourd'hui le même impôt dans le modèle. En réalité, l'impôt suit une valeur locative de 1970 qui dépend du quartier, du confort et de la catégorie. Cela touche tous les résultats par revenu.
- **Questions.** Laquelle des deux hypothèses devrait être le cas central ? La répartition à la surface fausse-t-elle les résultats par revenu, et dans quel sens ?

### Choix 2. Le coût du bâti, donc la valeur du sol

- **Ce que nous faisons.** Le sol est un reste : toute erreur sur le bâti s'y reporte.
- **L'enjeu.** Un coût du bâti de ±20 % déplace la part du sol à Lyon de 52 à 68 %, et à Paris de 70 à 80 %. Pour les quartiers les plus modestes, le signe en dépend dans deux territoires sur 17 : Épernay (−10,1 à +5,8 %, −0,7 % en cas central) et Bourg-en-Bresse (−2,2 à +10,6 %, +5,7 % en cas central). Le compte de 15 sur 17 passe donc à 16 ou à 14 selon le coût retenu. Dans les couronnes, il tient de peu : −5,3 à −0,1 % dans la couronne lilloise (revenus classés commune par commune) et −11,4 à −0,3 % dans la couronne lyonnaise (classés à l'échelle de la couronne).
- **Points faibles.** Le passage de la surface habitable à la surface brute (±0,05 déplace la valeur du bâti d'environ 7 %) est le maillon le moins sourcé. Les coûts viennent de sources publiques pour Paris, Lyon, leurs couronnes et les dix territoires ajoutés en décembre. Grenoble, Annemasse, Roubaix, Cahors, Figeac, Sète et La Rochelle gardent des valeurs pilotes.
- **À Brest, le coût du bâti est peut-être trop élevé.** Dans six communes de la métropole, le sol ne vaut plus que 26 à 39 % du total. À Guilers et à Bohars, 14 et 18 % des parcelles bâties atteignent la limite basse que le modèle fixe au sol (15 %). Avec le bas de la fourchette de coûts, les quartiers les plus modestes de Brest paient 9,7 % de moins au lieu de 12,5 %, et les plus aisés 21,8 % de plus au lieu de 26,0 % : aucun signe ne change.
- **L'âge des logements.** Chaque logement prend l'année de construction inscrite dans les Fichiers fonciers (91 % de l'emprise dans la commune médiane). Jusqu'au 24 décembre, presque tous les logements d'une commune avaient un même âge par défaut. Ces fichiers comptent environ 10 points de plus de logements d'avant 1946 que le recensement, et ignorent les rénovations.
- **La dépréciation est un jugement.** Un logement perd sa valeur sur 80 ans, jusqu'à un plancher de 25 %. Là où les prix dépassent nettement le coût de reconstruction, son âge est plafonné à 30 ans. Sans ce plafond, 95,5 % des parcelles bâties de Paris atteignaient la limite haute du sol (85 %). La sensibilité à ce choix n'est pas encore publiée.
- **Questions.** Le coût du logement social neuf est-il un bon indicateur du parc privé ancien ? Le plafond de 30 ans est-il défendable ?

### Choix 3. Le partage du sol entre parcelles d'un même quartier

- **Ce que nous faisons.** Le poids d'une parcelle est sa surface multipliée par la racine carrée de la densité de sa zone. Dans les zones peu denses, la surface au-delà de deux fois la parcelle médiane compte pour un quart ; au-delà de 5 000 m², pour les trois quarts, comme un terrain à diviser. Les grands sites non résidentiels (au-delà du 99ᵉ centile des surfaces de la commune) sont évalués comme un terrain nu voisin de même taille, × 0,45 en zone d'activité (0,35 à Lyon).
- **Points faibles.** La racine carrée est empruntée à des pratiques étrangères, pas estimée en France. La densité permise est approchée par la densité réalisée, faute de règles de PLU lisibles par machine. Les ventes de biens bâtis ne permettent pas de vérifier ce partage ; seules de rares ventes de terrains nus ou de biens à démolir le pourraient.
- **L'enjeu.** Ce choix pèse surtout sur les maisons et les petits immeubles, peu sur les groupes de revenu. Avec un exposant de 0,3 ou 0,7 au lieu de 0,5, l'impôt de la maison type bougeait d'environ 15 points à Lyon et Villeurbanne (essais faits sur une version antérieure du modèle).
- **Question.** Connaissez-vous des ventes de terrains, ou des bilans d'aménageurs, qui permettraient d'estimer ces paramètres ?

### Choix 4. Ce que veut dire « les quartiers les plus modestes »

- **Ce que nous faisons.** Les parcelles d'une commune sont classées selon le revenu médian de leur quartier (Filosofi 2021), puis coupées en cinq groupes. Les logements sociaux n'en font pas partie. Le site parle désormais des « logements des quartiers les plus modestes » (plutôt que des « 20 % de ménages les plus modestes »).
- **Points faibles.** Ce ne sont donc ni des ménages classés selon leur propre revenu, ni les deux premiers déciles nationaux. Le groupe rassemble de 12 % (Villeurbanne) à 33 % (Sète) des logements. Il peut contenir des ménages aisés, et des ménages modestes se trouvent dans les autres groupes.
- **Question.** Faut-il classer les logements plutôt que les parcelles ? Et la formulation retenue (« logements des quartiers les plus modestes ») est-elle assez honnête pour le grand public ?

### Choix 5. Qui supporte la taxe

- **Ce que nous faisons.** Le résultat décrit l'impôt dû par le propriétaire du logement. Il ne dit rien de ce qui passerait dans les loyers.
- **Point faible.** La taxe actuelle est déjà en partie dans les prix observés. Le modèle n'en corrige pas l'effet.
- **Question.** Cette limite suffit-elle à interdire de parler de « ménages » modestes ou aisés dans les titres ?

## 4. Les limites que nous connaissons déjà

- **Petites communes.** Le site avertit le lecteur en dessous de 50 ventes utilisables en cinq ans : Équennes-Éramecourt repose sur 8 ventes (note au-dessus de ses résultats) et Englos sur 40 (dans la couronne lilloise, signalée dans le tableau de la couronne). Marboz repose sur 141 ventes, Gimont sur 259. Aucune décomposition par revenu n'est publiée pour les trois communes rurales autonomes (Équennes-Éramecourt, Marboz, Gimont).
- **Décomposition en deux étapes.** Le site sépare l'effet du passage aux valeurs de marché et celui du passage au sol. Ce partage suppose que les loyers montent moins vite que les prix (élasticité de 0,8), d'après une seule étude française qui compare des communes entre elles (Chapelle et Eyméoud, 2022). Il ne change aucun résultat total.
- **Année fiscale.** Bourg-en-Bresse et Marboz utilisent les recettes de 2024, celles de 2025 n'étant pas publiées.
- **Bâtiments non résidentiels.** Leurs coûts viennent d'un seul guide commercial, à ±25 %.
- **Grandes parcelles d'habitation.** Leur surface est plafonnée, pas celle des terrains nus ni des grands sites non résidentiels.
- **Alsace-Moselle et Mayotte** sont absentes des données de ventes.

La liste complète est à la section 6 de la méthodologie.

## 5. Refaire les calculs

- **Code.** Dépôt public `alles-delenda-est/LVTShift`, dossier `lvtshift-fr`. L'installation est décrite dans `GUIDE.fr.md`.
- **Une commune.** `python run_commune.py villeurbanne`. Le programme télécharge la version du jour des sources publiques ; l'option `--cache-dir` permet de la conserver.
- **Tests.** `python test_units.py`, `python test_synthetic.py`, puis `pytest` (installé par `requirements-ci.txt`).

Les 221 communes ont été recalculées et republiées le 24 décembre 2026, avec la règle des grands sites non résidentiels et les aérodromes en foncier d'activité. Sans cette règle, 219 d'entre elles redonnent exactement les chiffres publiés auparavant ; les deux autres portent l'aéroport de Brest. Elles l'ont été de nouveau le 25 décembre, à partir des mêmes données d'entrée, avec l'année de construction de chaque logement : les chiffres publiés sont ceux de ce dernier calcul.

**Ce que nous avons vérifié le 23 décembre 2026 :**

| Territoires | Vérification | Résultat |
|---|---|---|
| Couronnes de Paris et de Lyon (179 communes) | Fichiers publiés reconstruits depuis les calculs conservés | Chiffres identiques |
| Quinze communes de la couronne lyonnaise | Calcul refait | Identique à la parcelle près |
| Onze communes présentées individuellement depuis l'origine | Recalculées le 23 décembre ; la copie des données de novembre n'a pas été conservée | Écart avec les chiffres de novembre : 1,7 point au plus pour un groupe de revenu (total et ménage type), 3,8 points pour une catégorie hors terrains nus, sans changement de signe |
| Dix territoires ajoutés en décembre | Recalculés le 23 décembre avec les coûts sourcés et republiés depuis ce calcul | Conclusions sur les revenus inchangées |

Les résultats par parcelle ne sont pas publiés.
