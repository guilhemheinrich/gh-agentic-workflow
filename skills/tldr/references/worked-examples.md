# tldr — worked examples

Both examples are invented. People, dates, figures and the endpoint exist only
to show the shape of a run. Runs are in French because the user writes French.
Word counts follow the SKILL.md rule (a token with a letter or a digit,
accents included; "%" alone, "?", ":" count for nothing; stage directions
excluded) and were measured with Python in a Docker container.

## Example A — direction, 1-minute daily slot

**Made-up example:** an engineer must tell the head of engineering that an
invoicing-import pipeline is 3 days late.

### Input (the user's words)

> Daily de lundi, il y aura Claire, la directrice technique, j'ai une minute max.
> Je dois parler du pipeline d'import de factures. En gros on devait livrer
> vendredi, mais le fournisseur envoie des CSV avec deux formats de date, du coup
> le parser plantait sur à peu près 8 % des lignes. J'ai passé deux jours à
> comprendre parce que les logs étaient tronqués, d'ailleurs il faudrait refaire
> le logging. J'ai aussi essayé une lib de parsing mais elle ne gérait pas les
> fuseaux. Le correctif est codé, il reste à rejouer les 40 000 factures de
> novembre en recette, ça prend une journée. Donc livraison mercredi, 3 jours de
> retard. Sauf que la clôture comptable est jeudi : si le rejeu révèle autre
> chose, on la rate. Je veux que Claire me dise si on prévient la compta
> maintenant ou si on attend le résultat du rejeu mercredi midi.

No question asked: message, audience, ask and time are all in the input.

### Output

**Hypothèses :** audience = direction (indiquée : « la directrice technique ») ·
budget = 1 min, 130 mots max, sans démo (indiqué) · demande = une décision
(indiquée).

**Script**

> L'import des factures sera livré mercredi, avec trois jours de retard. Cause
> trouvée : le fournisseur envoie ses dates sous deux formats, et notre
> traitement échouait sur environ une ligne sur douze de ses fichiers. Le
> correctif est codé ; il reste à repasser les factures de novembre en test,
> soit une journée. Le risque : la clôture comptable est jeudi. Si ce test
> révèle un autre problème, nous la manquons. Décision demandée : prévient-on la
> comptabilité maintenant, ou attend-on le résultat du test mercredi midi ?

82 mots (plafond 130) · environ 38 s de parole.

**Points critiques**

- A. Livraison mercredi, trois jours de retard ; correctif codé, test à repasser.
- B. Le risque porte sur la clôture comptable de jeudi.
- C. La décision attendue : prévenir la comptabilité maintenant ou attendre le
  test de mercredi midi.

**Coupé, et pourquoi**

- Les deux jours de diagnostic et les logs tronqués : historique, inutile à la
  décision. À garder sous la main si on te le demande.
- La refonte du logging : sujet à part. À garder sous la main si on te le demande.
- La librairie de parsing essayée : impasse sans conséquence pour Claire.
- « 40 000 factures » : remplacé par sa conséquence, « une journée ».
- « 8 % des lignes » : arrondi à « une ligne sur douze », même unité, sans terme
  technique.
- « CSV », « parser », « recette », « rejeu » : vocabulaire d'implémentation, remplacé ou retiré pour ce profil.

Dis-moi ce que tu veux remettre : si ça tient dans la marge (43 mots libres : 130 − 5 − 82) je
l'ajoute, sinon je te dis ce qui doit sortir.

## Example B — technical audience new to the topic, 2-minute demo

**Made-up example:** demoing an LLM-based extraction tool to backend developers
who have never used it.

### Input (the user's words)

> Jeudi je fais une démo à l'équipe backend, ils n'ont jamais touché à l'outil.
> C'est notre extracteur : tu lui donnes un PDF de bail et il sort un JSON avec
> le loyer, les dates, les parties. Derrière c'est un LLM avec un schéma JSON
> imposé, on a testé trois modèles avant de choisir, j'ai galéré des semaines sur
> le prompt, au début il inventait des montants. Maintenant chaque champ sort
> avec un score de confiance, et en dessous de 0,8 ça part en relecture humaine.
> Sur notre jeu de 200 baux on est à 94 % de champs corrects, environ 6 secondes
> par document. Je veux montrer l'upload, le JSON, et un cas où la confiance est
> basse. Ce que je veux, c'est qu'ils branchent le service de quittancement
> dessus, l'endpoint c'est POST /extractions. J'ai aussi l'historique des prompts
> et le dashboard des coûts à montrer.

One fact is missing, so one question is asked (time of a demo):

> **tldr :** Combien de temps dure ton créneau, démo comprise ?
> **Utilisateur :** 2 minutes.

### Output

**Hypothèses :** audience = techniques qui ne connaissent pas le sujet
(indiquée : « ils n'ont jamais touché à l'outil ») · budget = 2 min (demandé) ·
3 étapes de démo = 45 s, donc 162 mots max à l'oral · demande = brancher le
quittancement (indiquée).

**Script**

> Un bail en PDF contient un loyer, des dates, des parties. Notre extracteur lit
> le PDF et rend ces champs dans un fichier de données au format fixe, un JSON.
> Je vous le montre parce que je souhaite que vous y branchiez le service de
> quittancement.
>
> `[DÉMO 1 : upload d'un bail]` Je dépose un bail. Sur nos tests, la réponse
> arrive en six secondes environ par document.
>
> `[DÉMO 2 : le JSON]` Voici le résultat, dans le format fixe annoncé. Derrière,
> il y a un programme qui lit du texte et en tire ces champs : un modèle de
> langage. Il peut se tromper. Pensez à un stagiaire qui remplit un formulaire et
> marque au crayon les cases dont il doute.
>
> `[DÉMO 3 : un champ à confiance basse]` Ici, la note de certitude du champ,
> son score de confiance, est sous 0,8 : le champ part en relecture humaine. Sur
> nos 200 baux de test, 94 % des champs sont corrects.
>
> Pouvez-vous brancher le service de quittancement sur POST /extractions ?

150 mots (plafond 162) · environ 69 s de parole + 3 étapes × 15 s = 1 min 54 au total.

**Points critiques**

- A. L'outil transforme un bail PDF en JSON au format fixe.
- B. Il peut se tromper : sous 0,8 de confiance, le champ part en relecture
  humaine ; 94 % de champs corrects sur 200 baux testés.
- C. La demande : brancher le quittancement sur POST /extractions.

**Coupé, et pourquoi**

- Les trois modèles testés : historique du choix, sans effet sur leur
  intégration.
- Les semaines passées sur le prompt, les montants inventés au début : résumé en
  « il peut se tromper », la conséquence qui les concerne.
- L'historique des prompts : détail d'expert. À garder sous la main si on te le
  demande.
- Le dashboard des coûts : serait une quatrième étape de démo ; à 4 étapes le
  plafond tombe à 130 mots. À garder sous la main.
- « LLM » : remplacé par « un programme qui lit du texte… : un modèle de
  langage » (sens simple avant le terme) ; « schéma JSON imposé » : remplacé
  par « fichier de données au format fixe, un JSON ».

Dis-moi ce que tu veux remettre : si ça tient dans la marge (7 mots libres : 162 − 5 − 150) je
l'ajoute, sinon je te dis ce qui doit sortir.
