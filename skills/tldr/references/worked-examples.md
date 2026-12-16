# tldr — worked examples

Both examples are invented. People, dates, figures and the endpoint exist only
to show the shape of a run. Runs are in French because the user writes French.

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
budget = 1 min, 130 mots max (indiqué) · demande = une décision (indiquée).

**Script**

> L'import des factures sera livré mercredi, avec trois jours de retard. La
> cause est trouvée et corrigée : le fournisseur envoie ses dates sous deux
> formats, et une facture sur douze environ était rejetée. Il reste une étape :
> rejouer les factures de novembre en recette, soit une journée. Le risque : la
> clôture comptable est jeudi. Si le rejeu révèle un autre problème, nous la
> manquons. J'ai besoin d'une décision de ta part : est-ce qu'on prévient la
> comptabilité dès aujourd'hui, ou est-ce qu'on attend le résultat du rejeu
> mercredi midi ?

88 mots (plafond 130) · environ 41 s à l'oral.

**Points critiques**

- A. Livraison mercredi, trois jours de retard, cause corrigée.
- B. Le risque porte sur la clôture comptable de jeudi.
- C. La décision attendue : prévenir la comptabilité aujourd'hui ou mercredi midi.

**Coupé, et pourquoi**

- Les deux jours de diagnostic et les logs tronqués : historique, inutile à la
  décision.
- La refonte du logging : sujet à part. Rangé dans « disponible après la
  réunion » plutôt que supprimé.
- La librairie de parsing essayée : impasse sans conséquence pour Claire.
- « 40 000 factures » : remplacé par sa conséquence, « une journée ».
- « 8 % des lignes » : arrondi à « une facture sur douze », sans terme technique.
- « CSV », « parser » : vocabulaire d'implémentation, retiré pour ce profil.

**Phrase de clôture possible :** « Le détail du diagnostic et le sujet logging
sont disponibles après la réunion. »

Dis-moi ce que tu veux remettre, je retire autre chose pour rester sous les
130 mots.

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

One fact is missing, so one question is asked:

> **tldr :** Combien de temps dure ton créneau, démo comprise ?
> **Utilisateur :** 2 minutes.

### Output

**Hypothèses :** audience = techniques qui ne connaissent pas le sujet
(indiquée : « ils n'ont jamais touché à l'outil ») · budget = 2 min (demandé) ·
3 étapes de démo = 45 s, donc 162 mots max à l'oral · demande = brancher le
quittancement (indiquée).

**Script**

> Un bail en PDF contient un loyer, des dates, des parties. Notre extracteur lit
> le PDF et rend ces champs dans un JSON au format fixe. Je vous le montre parce
> que je vous propose d'y brancher le quittancement.
>
> `[DÉMO 1 : upload d'un bail]` Je dépose un bail. La réponse arrive en six
> secondes environ.
>
> `[DÉMO 2 : le JSON]` Voici le résultat : toujours les mêmes champs, votre code
> peut s'appuyer dessus. Derrière, il y a un modèle de langage, un programme qui
> lit du texte comme le fait un assistant conversationnel. Il peut se tromper.
> Pensez à un stagiaire qui remplit un formulaire et marque au crayon les cases
> dont il doute.
>
> `[DÉMO 3 : un champ à confiance basse]` Ici, la note de certitude du champ,
> son score de confiance, est sous 0,8 : il part en relecture humaine. Sur nos
> 200 baux de test, 94 % des champs sont corrects.
>
> Ma demande : branchez le service de quittancement sur POST /extractions.

143 mots (plafond 162) · environ 66 s de parole + 3 étapes × 15 s = 1 min 51.

**Points critiques**

- A. L'outil transforme un bail PDF en JSON au format fixe.
- B. Il peut se tromper, et il le signale : sous 0,8, relecture humaine ; 94 %
  de champs corrects sur 200 baux.
- C. La demande : brancher le quittancement sur POST /extractions.

**Coupé, et pourquoi**

- Les trois modèles testés : historique du choix, sans effet sur leur
  intégration.
- Les semaines passées sur le prompt, les montants inventés au début : résumé en
  « il peut se tromper », la conséquence qui les concerne.
- L'historique des prompts : détail d'expert. Rangé dans « disponible après la
  réunion ».
- Le dashboard des coûts : serait une quatrième étape de démo ; à 4 étapes le
  plafond tombe à 130 mots. Rangé dans « disponible après la réunion ».
- « LLM », « schéma JSON imposé » : remplacés par « modèle de langage » et
  « format fixe », définis à la première occurrence.

**Phrase de clôture possible :** « L'historique des prompts et le suivi des
coûts sont disponibles après la réunion. »

Dis-moi ce que tu veux remettre, je retire autre chose pour rester sous les
162 mots.
