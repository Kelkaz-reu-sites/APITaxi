# PostgreSQL et TimescaleDB — migration réalisée et preuves

## Sonde Redis du 27 décembre 2026

Le changement de sonde seul conserve les images et les volumes. Aucune
migration PostgreSQL n’est nécessaire. Exiger un `PONG` exact avec
`redis-cli -e ping | grep -qx PONG`. Le délai de grâce de 90 secondes
permet la relecture du journal. Vérifier la copie RDB et rejouer le journal
en mémoire temporaire hors réseau avant de modifier le conteneur.

Relever les identifiants des cinq services. Utiliser les contrôles
`check_idle` et `inspect_redis` de `patch_pg17_os.py`. En l’absence de demande
active, arrêter web, worker et beat, reconfirmer l’absence de course et relever
l’inventaire Redis. Recréer uniquement `taxi-redis` avec Compose de production,
`--no-deps --no-build --pull never --wait --wait-timeout 180`. Contrôler volume,
image, PONG, AOF et inventaire hors expirations normales. En cas de problème,
restaurer la définition précédente sur le même volume avant reprise. Redémarrer
les trois services existants et contrôler les cinq états, SQL et Redis.

## Correctifs système du 27 décembre 2026

La revue des images actives compte 21 occurrences HIGH dans l’image PG17.
Trois concernent glibc et 18 les bibliothèques liées aux trois outils Go.
Le build conserve les sources des deux exporteurs et de yq, impose Go 1.27.5,
x/net v0.64.0 et glibc au moins 2.35-0ubuntu3.19. Il vérifie les empreintes des
moteurs et la lecture du contrôle CA sous le compte postgres.

Les trois occurrences Redis concernent BusyBox. Le démarrage de httpd sous
OpenRC décrit par [Alpine](https://security.alpinelinux.org/vuln/CVE-2026-140044)
est absent du conteneur. Le correctif préventif passe les trois paquets à
1.37.0-r15 sur Alpine 3.21. Le binaire Redis 7.4.11 reste identique.
Construire `deploy/maintenance/Dockerfile.redis-os` depuis la racine du dépôt.
Les deux images locales sont épinglées par identifiant dans Compose.

### Procédure pour ce lot

1. Préserver les images, construire et scanner les deux candidats, y compris
   les avis sans correctif. Appliquer la [validation locale complète](#validation-locale-si-les-crédits-github-sont-épuisés)
   au commit exact et installer son reçu avec les journaux. L’audit du verrou
   lance explicitement Python 3.12 comme en CI. Le Python 3.14 choisi par
   défaut sur le PC tentait de compiler psycopg2. Vérifier le producteur de
   validation dans le commit cible et celui de la copie dans le commit actif.
   Extraire l’installateur et son module cutover_postgres du même commit cible.
2. Sauvegarder la base complète, vérifier le chiffrement et la copie sur PC,
   [publier le reçu](#preuve-pc-dune-sauvegarde-réelle). Restaurer dans un
   conteneur sans réseau sur mémoire temporaire. Comparer les tables,
   contraintes, index et extensions. La recette du 27 a retrouvé les
   45 tables applicatives et les six extensions. Seule `stats_minute`
   évoluait entre la sauvegarde et la comparaison en ligne.
3. Vérifier un RDB avec `redis-check-rdb`, en conserver une copie chiffrée
   sur le PC et la recharger sans réseau. Vérifier le retour PONG et les bases.
   Rejouer aussi une copie du journal AOF sur mémoire temporaire. Un ensemble
   Redis peut changer d’ordre de sérialisation au redémarrage. Comparer les
   empreintes triées de ses membres, puis contrôler les échéances absolues.
4. Utiliser uniquement `patch_pg17_os.py` de ce commit avec les paramètres
   de validation manuelle et de sauvegarde. Il exige l’absence de course active,
   arrête les applications, vérifie les données figées, les deux volumes
   existants, AOF et les empreintes des clés encore valides. Une différence
   après la bascule déclenche le retour aux images précédentes. Les images
   web, worker et beat restent inchangées. Le reçu attendu est
   `/var/backups/rezo-taxi-core/dependency-patch-20261227/receipt.json`.
5. Contrôler les cinq services, les connexions SQL/Redis de l’application,
   les points d’entrée de REZO et le scan complet des images actives.

## Correctifs du 27 novembre 2026

Les trois services applicatifs utilisent le verrou avec `dnspython 2.9.2`.
Les utilitaires pgBackRest exporter, PgBouncer exporter et yq sont reconstruits
avec `golang.org/x/net v0.62.0`. Le candidat conserve les empreintes de
PostgreSQL 17.11, TimescaleDB 2.31.0 et PostGIS 3.6.4. Compose épingle
l’image construite sur le VPS par son identifiant immuable.

La livraison manuelle utilise `operator_migration_proof.py validate` depuis le
poste opérateur. Installer le reçu et ses journaux selon la procédure de
[validation locale](#validation-locale-si-les-crédits-github-sont-épuisés).
Les deux installateurs acceptent `--manual-validation-proof` et
`--manual-validation-sha256` pour ce même commit. Ils vérifient les empreintes
des journaux et du workflow. Les images des trois services applicatifs portent
le SHA de la source et passent chacune le scan HIGH/CRITICAL.

Créer une sauvegarde complète avec le wrapper du VPS et publier le reçu de
copie avec `operator_migration_proof.py copy-backup --publish`. Restaurer cette
sauvegarde dans un PostgreSQL isolé utilisant l’image candidate. Vérifier les
tables et extensions restaurées, puis exécuter `patch_pg17_os.py` et enfin
`patch_app_os.py`. Le volume de production est
`rezo-taxi-core_taxi-postgres-17-data`. Les deux reçus sont conservés sous
`/var/backups/rezo-taxi-core/dependency-patch-20261127/`.

## Correctif APT du 5 novembre 2026 — reçu

Le scan intégral a détecté `CVE-2026-109518` dans APT : les trois applications
Ubuntu 24.04 et l’image PostgreSQL Ubuntu 22.04 sont concernées. Les seuils
Ubuntu sont respectivement **2.8.4ubuntu0.1** et **2.4.15ubuntu0.1**. Pendant le
bootstrap, `Acquire::Retries=0` applique la mitigation de l’avis officiel.

La nouvelle image PG17 épinglée est
`sha256:2efc3ece4a7ac579c53c04f7fc68cd065e91c531032df543b9303e7ec09c327c`.
La liste de paquets autorisés du lot historique est étendue uniquement à APT et
libapt ; les trois hashes moteurs restent identiques. Aucun schéma ou volume
n’est modifié. `patch_pg17_os.py` conserve la CI exacte, la sauvegarde complète
chiffrée fraîche vérifiée sur PC, le gel des writers, les empreintes des tables et
le retour à l’image précédente sur le même volume. Une restauration réelle du
backup est répétée dans un clone isolé avant activation.

`patch_app_os.py` reçoit les trois IDs immuables construits depuis le SHA validé
(label OCI vérifié), exige APT corrigé et un scan complet sans HIGH/CRITICAL,
puis remplace uniquement web/worker/beat, sans build implicite ni migration. Il
conserve le tag de production `8827452`, vérifie la santé et SQL/Redis et revient
aux trois images précédentes en cas d’échec. Le pin PG17 et son volume sont
contrôlés avant/après. Les reçus sont écrits sous
`/var/backups/rezo-taxi-core/os-patch-20261105/`.

Ces opérations sont exécutées avec le cache Trivy rafraîchi de REZO :
`TRIVY_CACHE_DIR=/var/lib/rezo-maintenance/trivy`. Les anciens reçus du
4 novembre restent historiques ; ils ne prouvent pas la réception de ce lot.

Réception du lot : source `8b5942c8caa573f17e8adecda661131bda531075`,
[CI complète 42060017206](https://github.com/Kelkaz-reu-sites/APITaxi/actions/runs/42060017206).
La base est reçue à **16:02 UTC**, les trois applications à **16:03 UTC**.
Le volume existant et les empreintes de toutes les tables applicatives avant/après
sont identiques ; les trois hashes de moteurs sont inchangés. La connexion réelle
SQL/Redis et les cinq services Taxi sont sains.

La sauvegarde `apitaxi-full-20261105T155511Z.tar.age` a été copiée sur PC, relue,
déchiffrée et restaurée dans le candidat isolé : **46 tables publiques**,
TimescaleDB 2.31.0, Toolkit 1.26.0 et PostGIS 3.6.4. SHA-256 du chiffré :
`babab407edff4c51bd27032147433c1f0d0433a38d27819e0330a847fb264ef6`.
Aucune restauration n’a été faite sur la production. Le conteneur d’essai et ses
données en tmpfs ont été supprimés.

Le scan complet du runtime REZO terminé à **16:04:37 UTC le 5 novembre** couvre
**9 conteneurs, 9 images, zéro HIGH/CRITICAL**, y compris les avis sans correctif.
La base Trivy officielle est mise à jour à 13:09 UTC, téléchargée à 16:04 UTC ;
les identités des conteneurs sont contrôlées avant/après le scan. Les reçus
serveur sont dans `os-patch-20261105/receipt.json` et `application-receipt.json`
sous le répertoire de sauvegarde ci-dessus ; la preuve finale est
`/var/lib/rezo-maintenance/scans/latest.json`. Les copies privées PC et la preuve
de restauration sont dans `immo/logs/maintenance/actions-20261105/`.

## Correctif système du 4 novembre 2026 — reçu

Le scan complet des conteneurs a détecté `CVE-2026-111497` sur
`libbrotli1 1.0.9-2build6`. Le [correctif Ubuntu Jammy](https://ubuntu.com/security/CVE-2026-111497)
est **1.0.9-2ubuntu0.1**. `Dockerfile.pg17-ca` n'autorise comme différences de
paquets que CA et Brotli ; les hashes PostgreSQL 17.11, TimescaleDB 2.31.0 et
PostGIS 3.6.4 sont vérifiés à la construction. Les trois outils Go précédemment
revus restent utilisables via `GO_TOOLS_SOURCE=rezo-taxi-pg17-tools:20261022`.

Le candidat construit sur le VPS est épinglé dans Compose :
`sha256:c71149e092dfa75876bbb7d9c5bc5ca8fd40c7d6b6ce24f7de63d0b279ff721c`.
Son scan intégral est sans HIGH/CRITICAL. La variante locale a démarré PG17 et
les extensions ; le backup du 4 novembre à 16:17 UTC a été copié, vérifié par
SHA-256, déchiffré et réellement restauré dans cette variante isolée sans réseau.
Le dump restaure également pgcrypto 1.3 et uuid-ossp 1.1.

`patch_pg17_os.py` exige la CI complète du SHA/branche exacts, le pin Compose
comme seul changement de configuration, le volume PG17 existant, les mêmes
octets de moteurs et un backup chiffré vérifié sur PC datant de moins d'une heure.
Il prend le verrou commun, suspend les trois writers, compare les empreintes
des tables applicatives avant/après le redémarrage, puis vérifie la vraie
connexion SQL/Redis de l'application avant le reçu. En cas d'échec, retour à
l'ancienne image **sur le même volume**, puis reprise des writers ; aucun dump
n'est restauré en production. Ce chemin ne remplace pas la procédure de
migration majeure ci-dessous.

Activation opérateur REZO (compte `debian`, pas un accès Kelkaz) :

```bash
sudo -n python3 /chemin/verifie/patch_pg17_os.py \
  --source-sha SHA_COMPLET_PUBLIE --ci-run RUN_CI_VERT \
  --backup apitaxi-full-20261104T161731Z.tar.age \
  --backup-sha256 85166c8a977e33da2a67fb400dc643e1d432f51cd94d26fa9139282446a93f51
```

Le reçu est `/var/backups/rezo-taxi-core/os-patch-20261104/receipt.json`.
**Réception réussie le 4 novembre à 16:48 UTC**, source `6345bb9`,
[CI 41869405458](https://github.com/Kelkaz-reu-sites/APITaxi/actions/runs/41869405458).
Le volume `rezo-taxi-core_taxi-postgres-17-data` et les empreintes applicatives
avant/après sont identiques ; les trois images des writers sont conservées.
La vraie connexion SQL/Redis a passé le contrôle après reprise. Le scan installé
de tous les conteneurs REZO est complet à 16:53 UTC : **9 conteneurs, 9 images,
zéro HIGH/CRITICAL**, y compris les avis sans correctif. La sauvegarde chiffrée
reste sur le PC ; les fichiers temporaires déchiffrés et le conteneur de
restauration ont été supprimés après validation.

Les preuves historiques suivantes décrivent le lot d'octobre.

**Production vérifiée le 22 octobre 2026 : PostgreSQL17.11, TimescaleDB2.31.0,
Toolkit1.26.0 et PostGIS3.6.4.** La bascule a été autorisée puis committée à
20:51:22 UTC. Les cinq services Taxi sont sains, sans redémarrage supplémentaire.
PostgreSQL17 est supporté jusqu'au **8 novembre 2029**, date vérifiée dans la
[politique officielle](https://www.postgresql.org/support/versioning/) le
22 octobre. L'ancien PostgreSQL14.6/TimescaleDB2.9.2 est conservé uniquement dans
son ancien volume, hors service.

## Bascule effective du 22 octobre

- Code validé et exécuté : `9d69c19120fd1d3e6cf4430e14ba5cf28e5c1669` ; treize contrôles locaux réels réussis, dont 266 tests applicatifs et 54 sous-tests. GitHub reste `not_used_no_credits`.
- Tag des trois applications conservé : `8827452`. L'invocation utilise explicitement `REZO_TAXI_CORE_IMAGE_TAG=8827452` ; le défaut `:local` désignait d'anciennes images et avait été refusé par le précontrôle.
- Reçu de commit : `/var/backups/rezo-maintenance-test-cutover-20261022T204944Z/COMMITTED`. Authentification SCRAM validée, aucune exposition du backend avant ses contrôles SQL/Redis et sa santé.
- Volume actif : `rezo-taxi-core_taxi-postgres-17-data`. Ancien volume conservé : `rezo-taxi-core_taxi-postgres-data` ; aucun retour automatique sur cet ancien volume après reprise des écritures.
- Les empreintes complètes de la base active avant exposition égalent la source gelée. Les deux jobs métier compression/rétention gardent leur configuration, leurs intervalles, limites, propriétaire et état `scheduled=true`. Le job système historique est remplacé comme prévu par TimescaleDB ; quatre jobs sont activés au total. Aucun correctif SQL de job n'a été nécessaire.
- Scan final des neuf conteneurs/huit images REZO : **0 HIGH/0 CRITICAL** ; audit CA des neuf conteneurs : zéro anomalie. Les conteneurs temporaires de migration sont supprimés.

Les preuves privées sont copiées sur le PC sous
`/home/phil/geo/.maintenance-backups/taxi/migration-20261022T204944Z/`.
L'empreinte complète source gelée et celle de PG17 avant exposition sont égales :
`4423aef9836e3e673e10ae67aa306711ff1214f462fc478fc6536f777144d9a3`.
Le backup pendant gel `apitaxi-full-20261022T204948Z.tar.age` a été réellement
copié, relu par SHA256 et déchiffré sur le PC avant la suite de la migration :
`9ad671774dfc3348451558c59f9eef01647dfaeebda99a83fcafc00233487821`.
Son reçu `--frozen --publish` a été mesuré avec les trois writers arrêtés.

Le vrai wrapper quotidien `/usr/local/sbin/rezo-taxi-core-backup` a ensuite
réussi avec PG17 actif : `apitaxi-full-20261022T205554Z.tar.age`, 2991012 octets,
SHA256 `2617baa8a59982562cdf10133db1ea318a20e68f2f1d716b48e01fcfee847e0c`.
Cette archive PG17 a également été copiée et déchiffrée sur le PC, avec
validation TAR/dump et reçu mesuré. Les JSON serveur restent
`storage_mode=local-only`, `offsite_verified=false` ; la preuve PC est séparée.

## Protocole éprouvé

Le skill `supabase-postgres-best-practices` a été lu avant les restaurations.
Le protocole suit les [consignes de restauration logique TimescaleDB](https://www.tigerdata.com/docs/deploy/self-hosted/backup-and-restore/logical-backup)
et le [traitement des incompatibilités de versions](https://www.tigerdata.com/docs/deploy/self-hosted/troubleshooting) :
restaurer avec la même version TimescaleDB, utiliser `timescaledb_pre_restore()`
et `timescaledb_post_restore()`, sans restauration parallèle, puis mettre à jour.
La branche 2.19 est la dernière compatible avec PostgreSQL 14 et sert de pont
vers PostgreSQL 17. Les [images HA](https://docs.tigerdata.com/self-hosted/latest/upgrades/upgrade-docker)
conservent les bibliothèques nécessaires aux versions précédentes.

`test_postgres_upgrade.sh` lit uniquement la production. Un snapshot MVCC exporté
maintient un même instant pour le dump complet et les comptages/empreintes ; les
écritures applicatives peuvent continuer pendant cet essai. Il restaure ensuite :

1. Le dump complet sur l'image exacte de production PG14.6 / TS2.9.2.
2. Le même répertoire de clone avec PG14.19, puis TS2.19.3 et les extensions compatibles.
3. Un nouveau dump sur un clone PG17.11, en créant d'abord TS2.19.3.
4. Les extensions finales : TS2.31.0, Toolkit1.26.0 et PostGIS3.6.4.

Les clones n'ont aucun réseau ni port publié, sont limités à 768 Mo/1 CPU,
sans capacités Linux, avec racine en lecture seule et seuls les répertoires
d'essai en écriture. Aucun socket Docker ni volume de production n'y est monté.
Le readiness attend PID1=`postgres`, puis trois lectures successives stables du
démarrage du serveur, pour éviter le serveur temporaire d'initialisation.

Images figées :

```text
Source : sha256:c6879ffd8d6167c82b2aa8df1d3941f586ce37ad485935cb6a46b68dd46b6b53
Pont : timescale/timescaledb-ha:pg14-ts2.19-all@sha256:127e0220562ee2e5b1abe001deb87670465bc55fca75aeaeaaf861b55734af47
Cible : timescale/timescaledb-ha:pg17.11-ts2.31.0-all@sha256:26e355e055c97d0a51afc415b71fa728dd85664fb24165d595cc8cd0c485b2fc
```

L'image **active à la réception d'octobre** était la variante CA et outils Go reconstruite sur le VPS
depuis cette même base :
`sha256:f180ded02bf7e10135f62ae8e6ab8b59425d406dbe1eacaa33a1439046e39c0a`
(`deploy/maintenance/Dockerfile.pg17-ca`). Le paquet CA et les trois binaires Go
ont changé ; les hashes des moteurs postgres/Timescale/PostGIS restent identiques.
Les bundles OS/pip/certifi passent le contrôle sans les racines retirées. Le pin
est l'ID immuable **mesuré sur le VPS Docker29**, sans tag local mutable ni
publication dans un registry.

La première variante CA-only `312856...` comportait encore 103 HIGH et deux
CRITICAL dans `pgbackrest_exporter`, `pgbouncer_exporter` et `yq`. Leurs sources
exactes ont été conservées, reconstruites avec Go1.27.3 et les modules corrigés
`x/crypto v0.57.0`, `x/net v0.60.0`, `x/text v0.42.0`, `x/oauth2 v0.27.0`. Les tests amont
s'exécutent sans réseau lors du build. Le smoke isolé valide les métriques
pgBackRest sur loopback, la CLI PgBouncer et une requête YAML/JSON avec yq.
La connexion réelle de l'exporter à un pooler PgBouncer n'est pas testée : aucun
pooler n'est configuré dans ce Compose.

Le scan **de l'ID exact sur le VPS**, terminé le 22 octobre à 20:17:14 UTC avec
Trivy0.76.1, retourne **0 HIGH et 0 CRITICAL**, sans ignore et avec les avis sans
correctif inclus. Il couvre Ubuntu, Python et les trois binaires Go.
Rapport : `/var/lib/rezo-maintenance/scans/pg17-candidate-20261022.json`, SHA256
`17821a0732cc8a414c3ed487f59495071b413c30c80061de670fe0e878f5967a`.
Copie PC privée et smoke CA/fonctions sous
`/home/phil/geo/.maintenance-backups/taxi/pg17-target-20261022/`.

La revue du scan, du smoke et de la répétition exacte a été donnée le 22 octobre ;
`TARGET_SECURITY_REVIEWED=True` enregistre cette revue pour ce pin uniquement.
La validation du SHA final, le backup frais vérifié sur PC et la décision de
fenêtre ont ensuite été obtenus avant la bascule effective.
Un ancien `PASS` ne suffit plus :
`rehearsal.json` lie l'image source/cible, les scripts et les empreintes mesurées,
et le contrôleur impose moins de 24 heures.

Entretien de la recette : Dependabot suit aussi les bases Docker sous
`/deploy/maintenance`. Le scan quotidien des images réellement en service
contrôle les bibliothèques Go incorporées. Phil revoit au moins chaque mois les
trois sources amont, leurs avis et les pins de dépendances du Dockerfile :

- [pgbackrest_exporter](https://github.com/woblerr/pgbackrest_exporter), commit de départ `ad666e8c2a4d72dc84b7186774b52c058b668565` ;
- [pgbouncer_exporter](https://github.com/prometheus-community/pgbouncer_exporter), version `0.9.0`, commit de départ `5716a88b8dc8ce887878b2bda832ff46d79f67d2` ;
- [yq](https://github.com/mikefarah/yq), version `4.54.1`, commit `504fc38780cc46be8444ea1b72fb55919fc0bfb0`.

La reconstruction garde ces sources pour préserver les fonctions et remplace
leur toolchain/transitives vulnérables. Les hashes des archives et le digest du
compilateur sont dans le Dockerfile. Les modules principaux reconstruits peuvent
être marqués `(devel)` dans le buildinfo Go : leur revue amont reste nécessaire
en complément de l'analyse des modules embarqués, qui couvre stdlib/transitives.
Une mise à jour de source impose ses tests upstream, les smokes des CLI, un scan
complet et une nouvelle restauration avant remplacement de la cible. Aucun
nouveau workflow Actions n'est activé par ce lot.

## Preuve du 22 octobre

Dernier essai réussi : `/var/backups/rezo-maintenance-test-20261022T201813Z` sur le
VPS REZO, avec l'image cible exacte `f180ded...`. Les quatre états restaurés sont
identiques octet par octet au fichier
d'empreintes source : **45 tables applicatives, dont 44 non vides, 68 indexes,
77 contraintes, 3 hypertables, 26 chunks et 37 définitions de séquences**, plus
contrôle du nombre d'objets volumineux. Aucun contenu de ligne ni hash de mot de
passe/role n'est affiché. Les empreintes de lignes sont des agrégats par table.

```text
Dump complet : 2970921 octets
SHA256 dump : 36b886977bb64e7d85655de844f17189a7429c3ae5059b8e921afb52d30b31fb
SHA256 evidence : 70c0f48db1235e04e444f1c31d76edfe38fdb3a6d6e21f1bdf0380621ddbe5fa
SHA256 rehearsal.json : 7528a6e23d111d2941e89846992867ad7d98257f55f8752b7522fed771fe327c
```

Les tables internes d'extension ne sont pas comparées entre versions, puisqu'une
mise à jour transforme leurs catalogues ; la restauration est complète et leurs
hypertables/chunks sont vérifiés séparément. Les définitions de séquences sont
comparées ; leurs valeurs courantes ne sont pas MVCC et peuvent avancer pendant
un dump avec écritures actives. La bascule finale gèle donc d'abord les writers.

Tous les conteneurs d'essai ont été supprimés. Répertoires conservés en `0700`,
dumps/logs en `0600`, uniquement sur le serveur. Le premier essai à 14:02 UTC
avait rencontré le redémarrage normal du serveur temporaire d'initdb du clone ;
la production n'avait pas redémarré. Les essais initiaux puis la répétition de
20:18 UTC sur la cible CA/Go ont réussi. Le conteneur source et son démarrage
sont restés inchangés pendant cette dernière répétition.

## Conditions appliquées à la bascule

- Livrer le code et obtenir la CI complète verte pour le SHA exact sur `rezo/internal-service-base`, ou la validation locale mesurée ci-dessous si GitHub Actions n'a plus de crédits. Une CI absente/rouge ne devient jamais une CI réussie.
- Préparer un commit séparé du Compose de production : image cible figée et nouveau volume logique `taxi-postgres-17-data`, nom effectif `rezo-taxi-core_taxi-postgres-17-data`. Le volume doit encore être absent. Conserver la déclaration de l'ancien volume pour le rollback.
- Ne pas exécuter `docker compose up` avec ce nouveau Compose avant l'outil de migration : une base vide ne doit pas démarrer à la place de l'ancienne.
- Créer un backup chiffré avec `deploy/backup_taxi_core.py --local-only`, copier l'archive et sa preuve sur l'ordinateur de Phil, puis vérifier la copie par relecture SHA-256 et déchiffrement age. Phil a écarté R2 comme destination de sauvegarde. Avant bascule, obtenir un reçu PC mesuré `--operator-receipt` de moins d'une heure, avec digest et inventaire courants (`database_image_id`, `application_image_id`, `source_checkout_sha`). Le JSON du backup serveur garde **`offsite_verified=false`** : aucune édition de ce booléen ne remplace le reçu séparé. Ne pas stocker la clé privée de déchiffrement sur le VPS.
- Garder les credentials applicatifs dans leur configuration protégée ; `roles.sql --no-role-passwords` ne sauvegarde pas les mots de passe. Prévoir leur restauration séparée pour une reprise après perte du serveur.
- Suspendre toute livraison concurrente pendant la fenêtre de bascule. L'invocation prend le verrou commun `/tmp/rezo-production-deploy.lock` avant `sudo`, en complément du verrou propre à l'outil.
- Utiliser `/opt/rezo-taxi-core/.env`, comme le Compose réellement en service. Le contrôle du 22 octobre a confirmé qu'il correspond aux variables live ; l'ancien `/etc/rezo-taxi-core/production.env` diffère sur le handoff et Sentry. L'outil vérifie la concordance des variables applicatives avant d'arrêter un service, sans afficher leurs valeurs.

## Recette contrôlée de la fenêtre du 22 octobre

Cette recette est conservée pour la traçabilité. La migration a été exécutée ;
ne pas la rejouer sur la base PG17 active. Ses gardes attendent l'ancienne image
et un volume cible absent. Toute autre migration exige une nouvelle revue.

### Validation locale si les crédits GitHub sont épuisés

L'outil `operator_migration_proof.py validate` s'exécute exclusivement depuis le
checkout PC `/home/phil/geo/rezo-taxi-core`, propre au SHA exact. Il exécute
réellement l'audit verrouillé, les tests de backup/migration et de l'application,
les trois builds et les contrôles des bibliothèques natives, du runtime et des CA.
Le Compose de test utilise un nom de projet isolé, `--no-deps` et aucun `.env`.
Les sorties restent dans des logs privés `0600`, le dossier en `0700`.

```bash
python3 -B deploy/maintenance/operator_migration_proof.py validate \
  --expected-prod-sha SHA_COMPLET_COMMIT_PRODUCTION \
  --output-dir /home/phil/geo/.maintenance-backups/taxi/validation-SHA
```

Le reçu `manual-validation.json` conserve `github_status=not_used_no_credits`,
les exits réels, les SHA-256 des logs, de l'outil et du workflow. Il est valable
24 heures pour ce SHA seulement. Un échec garde `status=failed` et bloque la
bascule. Après revue, copier ce dossier sur le VPS puis installer le reçu et
**tous ses logs** en root `0600` sous un dossier `0700`, par exemple
`/var/backups/rezo-taxi-core/manual-validation/SHA/`. Conserver le SHA-256 réel
du reçu affiché par l'outil pour `--manual-validation-sha256` ; le contrôleur
recalcule aussi chaque log. Cette préparation n'est pas une bascule.

### Preuve PC d'une sauvegarde réelle

Sur le PC, pour une archive précise créée par le wrapper serveur et un digest
revu, exécuter :

```bash
python3 -B deploy/maintenance/operator_migration_proof.py copy-backup \
  --archive apitaxi-full-HORODATAGE.tar.age \
  --sha256 SHA256_CHIFFRE_VERIFIE \
  --expected-prod-sha SHA_COMPLET_COMMIT_PRODUCTION \
  --publish
```

Le helper fait un **vrai pull SSH**, relit les octets locaux, déchiffre avec
`/home/phil/.local/bin/age -d -i /home/phil/.ssh/id_ed25519` (seul age lit la clé),
puis valide en mémoire le TAR limité aux trois entrées, l'identité du manifeste,
la signature `PGDMP`, la taille et le hash du dump. Aucun contenu de base ni clé
n'est affiché et aucun clair n'est écrit sur disque. L'archive est limitée à
512 Mio. `--publish` envoie seulement un reçu JSON vers le même VPS REZO : le
lecteur privilégié recalcule le hash serveur, compare le checkout/les images et
écrit un reçu root `0600` nommé `<archive>.operator-pc.json`. Aucune API de
stockage n'est contactée. Sans `--publish`, le reçu reste uniquement sur le PC.

### Précontrôle de la fenêtre

Lancer d'abord **sans `--execute`** : seule la vérification des préconditions est
faite. Remplacer les trois valeurs majuscules par les preuves de la livraison
exacte, puis faire relire la commande avant d'ajouter `--execute`.

```bash
/usr/bin/flock -n /tmp/rezo-production-deploy.lock \
  sudo -n env REZO_TAXI_CORE_IMAGE_TAG=8827452 \
  python3 /opt/rezo-taxi-core/deploy/maintenance/cutover_postgres.py \
  --expected-prod-sha SHA_COMPLET_COMMIT_PRODUCTION \
  --ci-run IDENTIFIANT_RUN_CI_VERT \
  --offsite-proof /CHEMIN_PROTEGE/apitaxi-full-HORODATAGE.tar.age.json \
  --offsite-sha256 SHA256_CHIFFRE_VERIFIE \
  --operator-receipt /var/backups/rezo-taxi-core/full/apitaxi-full-HORODATAGE.tar.age.operator-pc.json \
  --tested-directory /var/backups/rezo-maintenance-test-20261022T201813Z \
  --test-evidence-sha256 70c0f48db1235e04e444f1c31d76edfe38fdb3a6d6e21f1bdf0380621ddbe5fa
```

Le précontrôle puis l'exécution autorisée ont réussi sur le SHA `9d69c19`, avec
la preuve locale mesurée. La recette exige un checkout
propre au SHA attendu, la CI de ce SHA/branche/workflow réussie ou le reçu local
mesuré avec ses logs, l'image source
exacte, la preuve de restauration complète et un backup hors site de moins d'une
heure dont le chiffrement local correspond au SHA vérifié. Les commandes ne
mettent jamais les mots de passe dans leurs arguments ni dans leur sortie.

Pour utiliser la preuve locale, remplacer `--ci-run ...` par les deux options
`--manual-validation-proof /var/backups/rezo-taxi-core/manual-validation/SHA/manual-validation.json`
et `--manual-validation-sha256 SHA256_RECU_LOCAL_REVU`. Les deux modes sont
mutuellement exclusifs ; la sortie précise la source de validation.

Avec `--execute`, l'outil utilisé :

1. Arrête beat/worker/backend web, puis refait un backup local chiffré pendant le gel. Il affiche `FROZEN_BACKUP_READY` avec son basename/digest et attend au maximum dix minutes un **nouveau** reçu PC associé à cette archive. Depuis le PC, relancer `copy-backup` avec les valeurs affichées et **`--frozen --publish`** ; le serveur vérifie réellement que les trois writers sont arrêtés avant d'accepter ce reçu. Absence de PC/réseau, échec age/SHA ou reçu ancien : arrêt de l'opération et reprise de l'ancienne production avant exposition. Ce backup conserve encore les états normaux des jobs Timescale.
2. Sauvegarde leurs états, suspend la planification des jobs Timescale (compression, rétention et tâches système) et attend la fin des jobs actifs avant le dump final. Les restaurations d'essai ont montré que ces jobs existent ; arrêter seulement Celery ne les gèle pas.
3. Rejoue le protocole complet sur un nouveau jeu de clones, sans toucher à l'ancien volume.
4. Remplace l'authentification `trust` du clone par SCRAM, restitue au seul login `apitaxi` son mot de passe depuis l'environnement du conteneur source sans l'afficher, et prouve qu'un mauvais mot de passe TCP est refusé. Ce test d'authentification a aussi réussi sur le clone isolé le 22 octobre. Tous les jobs de la cible restent suspendus.
5. Arrête proprement le clone, préserve les paramètres de connexions/mémoire/workers actuels, puis copie son répertoire dans le nouveau volume.
6. Démarre PG17, recalcule les empreintes complètes et exige leur égalité avec la source gelée. Démarre le backend uniquement sur le réseau privé du Taxi Core, avec une surcharge Compose `!override`. Après sa santé HTTP, vérifie réellement la connexion SQL de l'application, les versions PG17/TS2.31 et Redis avant toute exposition au site. Le health HTTP seul ne teste pas la connexion SQL.
7. Écrit le reçu `COMMITTED`, restitue les états des jobs Timescale, attache l'alias `rezo-taxi-core-web` au réseau externe `rezo-internal`, puis reprend worker et beat.

La nouvelle base ne doit jamais être mise sur le réseau avec le `pg_hba.conf`
`trust` utilisé dans les essais sans réseau. Le clone d'essai a également une
capacité réduite (25 connexions/192 Mo de shared_buffers) : elle n'est pas reprise
comme nouveau réglage de production. L'outil conserve les valeurs du serveur
actuel dans `postgresql.auto.conf` après l'essai d'authentification.

**Rollback automatique seulement avant exposition** : tant que le backend ne peut
pas recevoir d'écritures, l'ancien volume/image peut être remis avec la surcharge
de rollback protégée. Après l'attachement externe, même une erreur ne doit plus
restaurer automatiquement l'ancien volume : cela perdrait les nouvelles écritures.
L'outil garde PG17 et signale l'erreur pour intervention. Tout attachement réseau
externe inattendu ou ambigu est traité comme une exposition possible. La reprise
des jobs internes est également considérée comme une frontière d'écriture : elle
survient après la santé du backend et l'écriture du reçu `COMMITTED`. Avant cette
frontière, le rollback rétablit aussi les états d'origine des jobs sur l'ancien
volume.

Timescale remplace son job interne 2 `policy_job_error_retention` par le job 3
`policy_job_stat_history_retention` pendant la mise à niveau 2.15. Le code conserve
explicitement son état de planification initial, conformément au
[script officiel de migration](https://github.com/timescale/timescaledb/blob/2.31.0/sql/updates/2.14.2--2.15.0.sql).
Tout autre changement inattendu d'identité d'un job interrompt la préparation.

Après succès, les versions réelles, les cinq services, les jobs, la sauvegarde
quotidienne PG17 et sa copie/déchiffrement PC ont été vérifiés. Les audits CA et
images complets sont verts ; aucun message de test n'a été envoyé. Les parcours
publics REZO et sa connexion à la base restent surveillés par les contrôles
existants. Ne supprimer aucun ancien volume avant validation séparée de sa
rétention.
