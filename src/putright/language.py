"""Is this text English? The gate knows how English writes a number, a rate and a "not". In another language it would pass "10 per hour" for "10 per day", so nothing is answered or corrected there, and a person gets it.

No model and no dependency: other scripts are seen by their letters, and other languages by the small words that no sentence does without. A short question, a product name and code decide nothing."""
from __future__ import annotations

import re
import unicodedata

ENGLISH = frozenset(
    "the a an is are was were be been am do does did can could will would should may must have has had how many much what when where which who why whose i you he she it we they my your our their his her its me us them "
    "this that these those there here and or but if then than so not no yes of to in on at for from with without by as per up over under after before until while about into out off only also any all each every some more most less "
    "get got give gets need want use using used one two both same other new old now still just too very again long often already".split())  # fmt: skip
# Words of the trade. They decide nothing against another language, but a list of features without a verb is still English.
TRADE = frozenset(
    "limit limits price prices pricing plan plans free paid pay cost costs charge charges fee fees refund month months monthly year years yearly day days daily hour hours hourly minute minutes second seconds week user users account accounts "
    "team business personal private public repository repositories storage pull pulls image images request requests rate unlimited included includes include maximum minimum size file files data seat seats subscription billing billed "
    "support access error build builds worker workers memory time number per-seat trial upgrade cancel sign signed login key api token version page answer question thanks please help hello hi".split())  # fmt: skip
OTHERS = {language: frozenset(words.split()) for language, words in {
    "German": "der das und ist nicht wie viele viel ich mein meine meinem meinen mit für fuer im ein eine einen einem auf kann können koennen gibt es den dem des zu zum zur von vom bei sind wir ihr sie oder auch kostet wenn nach ab kein keine keinen welche welcher pro sich aus nur noch wird werden habe haben bekomme bekommen kostenlos kostenlose stunde tag monat jahr enthält enthalten preis preise kosten wann beginnt neu bietet unbegrenzt was in am an die so",
    "French": "le la les des du est une et je mon ma mes combien avec pour dans que qui quel quelle quels puis pas ne sur au aux ce cette vous nous il elle sont par jour heure mois ans gratuit gratuite peut peux avez votre vos sans plus ou où à été être permet inclut comprend coûte de prix tarif tarifs illimité illimités",
    "Spanish": "el los las una unos cuántas cuántos cuanto cuánto cuantas cuantos cuántas que qué es y para con mi mis por puedo tengo del al se si sí como cómo está están hay mes día hora sin más gratis tiene tienen cuenta su sus lo le incluye incluyen permite permiten cuesta puede pueden de precio precios son ilimitado ilimitados ilimitada ilimitadas",
    "Portuguese": "os um uma não nao quantos quantas quanto meu minha posso com para você voce são sao em na nas dos das mais por mês dia hora conta grátis é ao pelo pela isso está inclui permite custa pode podem do da preço preços ilimitado ilimitados",
    "Italian": "il gli che di è quanti quante quanto posso con non sono mio mia della delle del nel nella per una uno sul gratuito gratuiti giorno ora mese anno ho hai ha come più senza costa consente di prezzo prezzi illimitati illimitato",
    "Dutch": "het een hoeveel ik mijn niet van voor met zijn wat kan hoe gratis dag uur maand jaar je jouw krijg krijgt zonder geen ook naar bij dit deze",
    "Hindi": "kya kitne kitna kitni hai hain mera meri mere mujhe ko ka ki ke se mein aap aapka kaise nahi nahin karna kar karo sakta sakte sakti milta milte milega liye aur kab kyun ek din ghante mahine paise wala toh bhi paisa lagta lagega chahiye kitnay hota hoga dena",
    "Tamil": "evlo evvalavu enna irukku iruku pannalam mudiyuma venum illa",
    "Telugu": "entha enta undi cheyyocha kavali ledu",
    "Turkish": "kaç bir ve için icin nasıl nasil ne kadar var mı mi benim hesap ücretsiz ucretsiz günde saat değil degil ile bu çok",
    "Indonesian": "berapa saya yang dan untuk apa bisa tidak ada dengan ini itu gratis akun per-hari sehari bulan dari ke",
    "Polish": "ile jest czy jak nie na się sie mogę moge mam dla z w konto darmowe dziennie godzinę miesiąc jaki jest są kosztuje cena",
    "Swedish": "hur många manga och är jag inte på det ett en för kan min mitt gratis per-dag månad med utan mycket kostar koster",
    "Danish or Norwegian": "hvad hva hvor mange koster jeg ikke er og det kan gratis måned mye meget",
    "Czech": "kolik stojí stoji je mohu mám zdarma měsíc měsíčně kč",
    "Vietnamese": "giá bao nhiêu nhieu là gì có không của cho mỗi ngày tháng miễn phí",
    "Romanian": "cât cat costă costa câte este pe lună zi pentru gratuit",
    "Hungarian": "mennyibe kerül hány mennyi a az van és nem ingyenes havonta naponta",
    "Finnish": "paljonko maksaa kuinka monta on ei ja saan voi ilmainen kuukaudessa päivässä",
    "Filipino": "magkano ang ng mga ilan ba ako libre bawat",
}.items()}  # fmt: skip
# Words of the trade that other languages have borrowed. Any other word of TRADE beside a single foreign word means that it is a name: "Koster AI pricing?"
BORROWED = frozenset("limit plan team business personal free trial pull pulls image images build builds worker workers user account token login key api version storage repository support upgrade request requests".split())
SHARED = ENGLISH | TRADE | {"pro", "plus", "premium", "gratis", "hat", "ma", "ha", "le", "la", "na", "sur", "se", "si", "lo", "al", "es", "ne", "ab", "om", "e", "o", "y", "z", "w", "en", "ko", "ka", "ki", "ke", "mi", "var", "min", "di", "san", "del", "hora", "das", "os", "ou", "de", "da", "je", "er", "on", "ei", "ja", "ba", "az", "van", "og", "zi", "pe", "cat", "costa", "bao", "phí", "cho", "illa", "die", "neu"}
CODE, NO_WORD = re.compile(r"```.*?(?:```|\Z)|`[^`]*`", re.S), re.compile(r"https?:|www\.|[/\\@_=<>{}|$]|\w\.\w|--|::")  # "docs.example/limits" and "a_name" are written the same in every language
MARKED = re.compile(r"[¿¡ßñãõøåæœçşğıłżźćęąřěůőűăâîț]")  # for lower-case text: with re.I the Turkish letter would match every plain "i"


def _script(word: str) -> str:
    """LATIN, CYRILLIC, DEVANAGARI and so on."""
    return next((unicodedata.name(c, "").split(" ")[0] for c in word if c.isalpha() and c not in "µμΩ"), "")


def foreign(text: str) -> str:
    """What it is written in instead: "German", "Cyrillic letters" or "another language". Nothing if it is English, or too short to tell."""
    # The vowel signs of Indian scripts are no letters to Python, and would cut a word into pieces of one letter
    plain = "".join("" if c in "\u200c\u200d" else "\u02bc" if unicodedata.category(c)[0] == "M" else c for c in unicodedata.normalize("NFC", " ".join(w for w in CODE.sub(" ", text).split() if not NO_WORD.search(w))))
    words = re.findall(r"[^\W\d]+(?:['’][^\W\d]+)*", plain)
    others = [w for w in words if len(w) > 1 and _script(w) not in ("LATIN", "", "MICRO") or _script(w) in ("CJK", "HIRAGANA", "KATAKANA", "HANGUL")]
    if others and (len(others) > 1 or len(words) < 4) and 5 * len(others) >= len(words):
        return {"CJK": "Chinese or Japanese", "HIRAGANA": "Japanese", "KATAKANA": "Japanese", "HANGUL": "Korean"}.get(script := _script(others[0]), f"{script.title()} letters")
    small = [w.lower().replace("’", "'") for w in words if _script(w) == "LATIN"]
    english = [w for w in small if w in ENGLISH or "'" in w and w.split("'")[0] in ENGLISH | {"don", "doesn", "isn", "won", "aren", "didn", "couldn", "let"}]
    found = {language: [w for w in small if w in known and w not in TRADE] for language, known in OTHERS.items()}
    language, hits = max(found.items(), key=lambda x: (len([w for w in x[1] if w not in SHARED]), len(x[1])))
    sure, others = [w for w in hits if w not in SHARED], [w for w in english if w not in OTHERS[language]]  # "was" and "in" are German as well
    alone = not others and not any(w in TRADE and w not in BORROWED for w in small)
    if sure and len(hits) > len(others) and (len(hits) > 1 and (alone or len(sure) > 1) or alone and (len(sure[0]) > 3 or MARKED.search(plain.lower()))):
        return language
    told = [w for w in small if len(w) > 2]
    if len(told) > 7 and not english and not any(w in TRADE for w in told) and len({w for w in told}) > 5:
        return "another language"
    return ""
