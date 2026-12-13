"""Dizionario ricambi BMW boxer 2V: italiano -> tedesco.

Ogni voce: forme italiane | forme tedesche | classe di ingombro | parole da escludere.
Classi: P = piccolo (busta/scatola piccola), M = medio (scatola fino a ~5 kg),
G = grande (scatola grande, 5-20 kg), X = ingombrante (telaio, carter, forcella...).

Le forme sono separate da '|'. Il plurale italiano della prima parola viene
aggiunto da solo (cilindro -> cilindri, pompa -> pompe); i plurali irregolari
vanno scritti a mano. Le forme tedesche vengono confrontate anche con le
varianti ae/oe/ue (Stößel = Stoessel = Stossel).

Si può estendere senza toccare il codice con il file dizionario_extra.csv.
"""

from __future__ import annotations

import csv
import os
import re
from dataclasses import dataclass, field
from typing import List, Optional, Pattern, Tuple

from .testo import normalizza, varianti_umlaut

# italiano | tedesco | classe | escludi
_VOCI = [
    # --- motore
    ("cilindro|canna cilindro", "zylinder|laufbuchse", "M",
     "zylinderkopf|kopf|kopfe|testata|testate|bremszylinder|hauptbremszylinder|radbremszylinder|"
     "pompa freno|nehmerzylinder|geberzylinder|schloss|schließzylinder|serratura|blocchetto"),
    ("testata|testa cilindro", "zylinderkopf|zylinderkopfe|zylinderkoepfe", "M",
     "ventildeckel|deckel|coperchio|haube"),
    ("pistone", "kolben", "P", "kolbenring|kolbenringe|bremskolben|freno|bremse|fasce|segmenti|pinza|sattel"),
    ("fasce elastiche|segmenti pistone|fascia elastica", "kolbenringe|kolbenring|kolbenringsatz", "P", ""),
    ("spinotto", "kolbenbolzen", "P", ""),
    ("biella", "pleuel|pleuelstange|pleuelstangen", "P", "lagerschale|lagerschalen|bronzina|bronzine"),
    ("albero motore", "kurbelwelle", "G", "lager|simmerring|wellendichtring|paraolio|sensor"),
    ("albero a camme|asse a camme", "nockenwelle", "M", "nockenwellenrad|ingranaggio|kette"),
    ("punteria", "stößel|tassenstößel|ventilstößel", "P", "stößelstange|stößelstangen|asta|aste|rohr"),
    ("asta punteria|aste punterie", "stößelstange|stößelstangen|stößelrohr", "P", ""),
    ("bilanciere", "kipphebel", "P", "bock|lagerbock|achse"),
    ("valvola", "ventil|ventile|einlassventil|auslassventil", "P",
     "ventildeckel|deckel|feder|ventilfeder|sitz|ventilsitz|fuhrung|ventilführung|reifenventil|"
     "benzinhahn|coperchio|molla|guida"),
    ("molla valvola", "ventilfeder|ventilfedern", "P", ""),
    ("guida valvola|guidavalvola", "ventilführung|ventilführungen", "P", ""),
    ("coperchio valvole|coperchio punterie|coperchio testata", "ventildeckel|zylinderkopfdeckel|ventilhaube",
     "M", ""),
    ("coppa olio", "ölwanne", "M", "dichtung|guarnizione"),
    ("pompa olio", "ölpumpe", "P", ""),
    ("filtro olio", "ölfilter", "P", "deckel|coperchio"),
    ("radiatore olio", "ölkühler", "M", "schlauch|leitung|tubo|halter"),
    ("astina olio|asta livello olio", "ölmessstab|ölpeilstab", "P", ""),
    ("carter motore|basamento|blocco motore", "motorgehäuse|motorblock|kurbelgehäuse", "X",
     "deckel|coperchio"),
    ("motore", "motor|komplettmotor", "X",
     "motorgehäuse|motorblock|motorschutz|motordeckel|anlasser|teile|ricambi|halter|schutz|deckel|"
     "lager|schraube|aufhangung|coperchio|supporto"),
    ("coperchio motore anteriore|coperchio alternatore|coperchio distribuzione",
     "motordeckel|lichtmaschinendeckel|stirndeckel|steuergehäusedeckel|frontdeckel", "M", ""),
    ("catena distribuzione", "steuerkette", "P", "spanner|schiene|rad"),
    ("tendicatena", "kettenspanner|steuerkettenspanner", "P", ""),
    ("ingranaggio distribuzione|pignone albero a camme", "nockenwellenrad|kurbelwellenrad|steuerrad", "P", ""),
    ("volano", "schwungscheibe|schwungrad", "M", "schrauben"),
    ("disco frizione", "kupplungsscheibe|kupplungsbelag", "P", ""),
    ("spingidisco|piatto frizione", "druckplatte|anpressplatte", "P", ""),
    ("frizione|kit frizione", "kupplung|kupplungssatz", "M",
     "kupplungszug|zug|hebel|leva|cavo|geber|nehmer|armatur|schalter"),
    ("motorino avviamento|motorino di avviamento", "anlasser|starter", "M",
     "relais|rele|ritzel|magnetschalter|knopf|schalter|taster|pulsante|kabel|kohlen|spazzole|"
     "deckel|zahnkranz|freilauf|starterzug|choke"),
    ("alternatore", "lichtmaschine", "M",
     "regler|riemen|deckel|kohlen|spazzole|regolatore|diodenplatte|diodi|kabel|lichtmaschinendeckel"),
    ("rotore alternatore|rotore", "rotor|lichtmaschinenrotor|anker", "P", "bremse|bremsscheibe"),
    ("statore|statore alternatore", "stator|lichtmaschinenstator", "P", ""),
    ("regolatore di tensione|regolatore tensione|regolatore", "regler|spannungsregler|laderegler", "P",
     "vergaser|carburatore|ventil|tacho|leerlauf"),
    ("piastra diodi|diodi", "diodenplatte|gleichrichter|diodenträger", "P", ""),
    ("modulo accensione|centralina accensione", "zündsteuergerät|zündmodul|zündsteuerteil|zündbox", "P", ""),
    ("bobina|bobina accensione", "zündspule|zündspulen", "P", "kabel|stecker"),
    ("puntine|puntine platinate", "unterbrecher|unterbrecherkontakt", "P", ""),
    ("anticipo|anticipo centrifugo", "fliehkraftversteller|zündversteller|fliehkraftregler", "P", ""),
    ("sensore hall|pick up accensione", "hallgeber|impulsgeber|hallsensor", "P", ""),
    ("candela", "zündkerze|zündkerzen", "P", "stecker|kabel|pipetta|schlussel|chiave"),
    ("pipetta candela|cavo candela", "zündkerzenstecker|kerzenstecker|zündkabel", "P", ""),
    ("carburatore|carburatori bing|bing", "vergaser|bing vergaser", "M",
     "dichtung|düse|dusen|schwimmer|nadel|membran|reparatursatz|reparatur|rep satz|gummi|"
     "ansaugstutzen|galleggiante|spillo|getto|membrana|kit|deckel|zug|seilzug|cavo|nadeldusen|"
     "flansch|halter|synchron|sync"),
    ("membrana carburatore", "vergasermembran|membran|membrane", "P", ""),
    ("galleggiante", "schwimmer", "P", ""),
    ("spillo conico", "düsennadel|nadel", "P", ""),
    ("getto|getto massimo|getto minimo", "düse|hauptdüse|leerlaufdüse|nadeldüse", "P", ""),
    ("collettore aspirazione|manicotto aspirazione", "ansaugstutzen|ansaugkrümmer|vergaserstutzen", "P", ""),
    ("cassa filtro|scatola filtro aria", "luftfilterkasten|luftfiltergehäuse|luftfilterdeckel", "M", ""),
    ("filtro aria", "luftfilter", "P", "kasten|gehause|deckel"),
    ("filtro benzina", "benzinfilter|kraftstofffilter", "P", ""),
    # --- scarico
    ("impianto di scarico|impianto scarico|scarico", "auspuff|auspuffanlage", "G",
     "krümmer|krümmermutter|halter|schelle|dichtung|ghiera|fascetta|schalldämpfer|endtopf"),
    ("silenziatore|marmitta|terminale", "schalldämpfer|auspufftopf|endtopf|endschalldämpfer", "G",
     "halter|schelle|dichtung"),
    ("collettore di scarico|collettori di scarico|collettore scarico", "krümmer|auspuffkrümmer|krümmerrohr",
     "M", "mutter|krümmermutter|ghiera|schelle|dichtung"),
    ("ghiera collettore|ghiera scarico", "krümmermutter|ringmutter|auspuffmutter", "P", ""),
    # --- trasmissione
    ("cambio", "getriebe|schaltgetriebe", "G",
     "getriebedeckel|deckel|welle|zahnrad|lager|dichtung|hebel|leva|schalthebel|ol|oil|olio|"
     "gehausedeckel|coperchio|tacho|anzeige|kupplung"),
    ("coperchio cambio", "getriebedeckel|getriebegehäusedeckel", "M", ""),
    ("cardano|albero di trasmissione|albero cardanico", "kardanwelle|kardan|antriebswelle", "M",
     "kardanantrieb|hinterachsantrieb|endantrieb|gelenk|manschette|faltenbalg|soffietto"),
    ("coppia conica|trasmissione finale|scatola coppia conica", "hinterachsantrieb|kardanantrieb|"
     "hinterradantrieb|endantrieb|achsantrieb|winkelgetriebe", "G", "deckel|dichtung|lager"),
    # --- ciclistica
    ("telaio", "rahmen|hauptrahmen", "X",
     "kennzeichenrahmen|heckrahmen|rahmenheck|hilfsrahmen|spiegelrahmen|papiere|brief|fahrzeugbrief|"
     "schild|typenschild|lack|bilderrahmen|gepäckträger|kofferrahmen|rahmenschutz"),
    ("telaietto posteriore|telaio posteriore|codone", "heckrahmen|rahmenheck|hilfsrahmen", "G", ""),
    ("forcellone", "schwinge|hinterradschwinge|hinterschwinge", "X", "lager|gummi|lagerung|schutz"),
    ("forcella|forcella anteriore", "gabel|telegabel|vorderradgabel", "X",
     "gabelbrücke|gabelfeder|gabelol|simmerring|gabelschutz|gabelstabilisator|faltenbalg|gabelholm|"
     "standrohr|gabelschloss|piastra|stelo|molla|olio|paraolio"),
    ("stelo forcella|steli forcella", "standrohr|standrohre|gabelholm|gabelholme|gabelrohr", "G", ""),
    ("piastra forcella|piastre forcella", "gabelbrücke|gabelbrücken", "M", ""),
    ("molla forcella|molle forcella", "gabelfeder|gabelfedern", "P", ""),
    ("ammortizzatore|mono ammortizzatore", "federbein|federbeine|stoßdämpfer", "M",
     "lenkungsdämpfer|lenkungsdaempfer|sterzo|gummi|buchse|feder"),
    ("ammortizzatore di sterzo|ammortizzatore sterzo", "lenkungsdämpfer", "P", ""),
    ("cavalletto centrale|cavalletto", "hauptständer|kippständer", "M", "feder|bolzen|gummi|molla"),
    ("cavalletto laterale", "seitenständer", "P", "feder|schalter|molla"),
    ("pedana|poggiapiedi", "fußraste|fußrasten|fußrastenanlage", "P", "gummi|gommino|halter"),
    ("serbatoio|serbatoio benzina", "tank|benzintank|kraftstofftank", "G",
     "tankdeckel|deckel|tappo|emblem|schloss|hahn|benzinhahn|tankrucksack|pad|aufkleber|"
     "tankschloss|tankpad|dichtung|gummi|halter|tankgummi|rubinetto|logo|stemma"),
    ("tappo serbatoio", "tankdeckel|tankverschluss", "P", ""),
    ("rubinetto benzina", "benzinhahn|kraftstoffhahn", "P", "dichtung"),
    ("sella", "sitzbank|sitz", "G", "bezug|coprisella|schloss|haken|gummi|fodera|sitzbankschloss"),
    ("parafango", "kotflügel|schutzblech", "M", "halter|strebe|staffa"),
    ("carenatura|carena", "verkleidung|vollverkleidung", "G",
     "halter|scheibe|schraube|innenverkleidung|cockpitverkleidung|seitenverkleidung"),
    ("cupolino", "cockpitverkleidung|lenkerverkleidung|windschild", "M", "halter|scheibe|schraube"),
    ("parabrezza|cupolino trasparente", "windschutzscheibe|scheibe|windscheibe", "M", "brems"),
    ("fianchetto|fianchetti|coperchio laterale", "seitendeckel|seitenverkleidung", "M", "emblem|halter"),
    ("borsa laterale|valigia|valigie laterali|borse laterali", "koffer|seitenkoffer|krauser", "G",
     "halter|trager|kofferhalter|kofferschloss|schloss|schlussel|kofferträger|innentasche"),
    ("portapacchi", "gepäckträger", "M", "koffer|tasche"),
    ("paramotore|paracilindri|protezione cilindri", "sturzbügel|zylinderschutz|schutzbügel", "M", ""),
    # --- comandi e manubrio
    ("manubrio", "lenker", "M",
     "lenkerende|lenkerenden|lenkergewicht|lenkerarmatur|armatur|klemmbock|griff|griffe|schalter|"
     "verkleidung|lenkerverkleidung|lenkerschloss|tasche|halter"),
    ("semimanubrio|semimanubri", "stummellenker", "P", ""),
    ("blocchetto comandi|comandi al manubrio|devioluci", "lenkerarmatur|schalterarmatur|lenkerschalter|"
     "armatur", "P", ""),
    ("leva freno", "bremshebel|handbremshebel", "P", "fußbremshebel|pedale"),
    ("leva frizione", "kupplungshebel", "P", ""),
    ("leva cambio|pedale cambio", "schalthebel|fußschalthebel", "P", ""),
    ("pedale freno", "fußbremshebel|bremspedal", "P", ""),
    ("leva avviamento|pedale avviamento|kickstarter", "kickstarter|kickstarterhebel", "P", ""),
    ("comando gas|manopola gas", "gasgriff|drehgriff", "P", "gummi"),
    ("manopola|manopole", "griff|griffe|lenkergriffe|griffgummi", "P", "gasgriff|haltegriff"),
    ("cavo frizione", "kupplungszug|kupplungsseil", "P", ""),
    ("cavo acceleratore|cavo gas", "gaszug|gasseil", "P", ""),
    ("cavo starter|cavo aria", "chokezug|starterzug", "P", ""),
    ("cavo contachilometri|flessibile contachilometri", "tachowelle", "P", ""),
    # --- strumenti e impianto elettrico
    ("contachilometri|tachimetro", "tachometer|tacho", "P",
     "tachowelle|welle|antrieb|ritzel|halter|glas|ring|birne|lampe|gehause|gummi|drehzahlmesser"),
    ("contagiri", "drehzahlmesser", "P", "welle|antrieb|halter|glas|gehause"),
    ("cruscotto|strumentazione", "instrumente|cockpit|kombiinstrument|instrumententrager", "M",
     "verkleidung|cockpitverkleidung|glas|birne|lampe"),
    ("faro|faro anteriore|proiettore", "scheinwerfer", "M",
     "halter|birne|lampe|glas|ring|zierring|einsatz|gehause|schutz|lampenhalter"),
    ("fanale posteriore|fanalino posteriore|luce posteriore", "rücklicht|rückleuchte|heckleuchte", "P",
     "birne|lampe|glas|halter"),
    ("freccia|frecce|indicatore di direzione", "blinker", "P", "relais|rele|schalter|birne|lampe|glas|halter"),
    ("specchietto|specchio|specchietti", "spiegel|rückspiegel", "P", "glas|halter"),
    ("clacson|avvisatore acustico", "hupe|horn|signalhorn", "P", "knopf|schalter|taster|pulsante"),
    ("batteria", "batterie", "M", "kabel|halter|batteriekasten|kasten|pol|ladegerat|caricabatterie"),
    ("cablaggio|impianto elettrico", "kabelbaum", "M", ""),
    ("rele|rele frecce", "relais|blinkrelais|blinkgeber", "P", ""),
    ("blocchetto accensione|chiave accensione", "zündschloss|zündschlüssel", "P", ""),
    ("serratura|blocchetto chiavi|set serrature", "schloss|schließzylinder|schlosssatz|schlossersatz", "P",
     "zylinderkopf|tankdeckel"),
    # --- ruote e freni
    ("cerchio|cerchione", "felge|felgen", "G", "band|felgenband|reifen|schlauch|camera"),
    ("ruota anteriore", "vorderrad|vorderradfelge", "G", "bremse|nabe|lager|schutzblech|kotflügel"),
    ("ruota posteriore", "hinterrad|hinterradfelge", "G", "bremse|nabe|lager|schutzblech|kotflügel"),
    ("ruota", "rad|speichenrad|gussrad", "G",
     "lager|nabe|bremse|antrieb|zahnrad|steuerrad|schwungrad|kettenrad|tachoantrieb"),
    ("raggio|raggi", "speiche|speichen|speichensatz", "P", ""),
    ("mozzo|mozzo ruota", "radnabe|nabe", "M", "lager|deckel"),
    ("disco freno|dischi freno", "bremsscheibe|bremsscheiben", "M", "belag|belage|schrauben"),
    ("pinza freno|pinza", "bremssattel|bremszange", "M", "belag|belage|reparatur|halter|kolben|pistoncino"),
    ("pompa freno", "hauptbremszylinder|bremspumpe|handbremszylinder", "P", "reparatur|deckel|kolben"),
    ("tamburo freno|tamburo", "bremstrommel|trommelbremse|bremsnabe", "M", ""),
    ("ganascia|ganasce|ganasce freno", "bremsbacken|bremsbacke", "P", ""),
    ("pastiglia|pastiglie|pastiglie freno", "bremsbelag|bremsbeläge|bremsklötze", "P", ""),
    ("tubo freno|tubi freno", "bremsleitung|bremsschlauch|bremsleitungen", "P", ""),
    ("pneumatico|gomma|copertone", "reifen", "M", "felge|rad|schlauch|camera"),
    # --- minuteria e varie (spesso da vendere in blocco)
    ("paraolio|paraoli", "simmerring|wellendichtring|simmering", "P", ""),
    ("cuscinetto|cuscinetti", "lager|kugellager|rillenkugellager|kegelrollenlager", "P", "lagerbock"),
    ("cuscinetti sterzo|cuscinetto sterzo", "lenkkopflager", "P", ""),
    ("bronzina|bronzine", "lagerschale|lagerschalen|gleitlager", "P", ""),
    ("guarnizione testata", "zylinderkopfdichtung|kopfdichtung|zylinderfussdichtung", "P", ""),
    ("kit guarnizioni|serie guarnizioni|guarnizioni motore", "dichtungssatz|motordichtsatz|dichtsatz", "P", ""),
    ("guarnizione|guarnizioni", "dichtung|dichtungen", "P", ""),
    ("silent block|silentblock", "silentblock|silentlager|gummilager", "P", ""),
    ("portatarga", "kennzeichenhalter|kennzeichenträger", "P", "beleuchtung"),
    ("emblema|stemma|logo", "emblem|embleme|plakette", "P", ""),
    ("borsa attrezzi|attrezzi di bordo|kit attrezzi", "bordwerkzeug|werkzeugsatz|werkzeugtasche", "P", ""),
    ("manuale officina|manuale|libretto", "werkstatthandbuch|reparaturanleitung|handbuch|"
     "fahrerhandbuch|betriebsanleitung", "P", ""),
    ("catalogo ricambi|catalogo", "ersatzteilkatalog|teilekatalog|ersatzteilliste", "P", ""),
]

# parole che nei titoli indicano un accessorio o un annuncio che non è il pezzo
ESCLUSIONI_GENERALI = [
    "dichtung", "guarnizion", "o-ring", "schraube", "schrauben", "vite", "viti", "bullone", "mutter",
    "dado", "stehbolzen", "prigionier", "aufkleber", "adesiv", "decal", "sticker", "modellbau", "modellin",
    "miniatur", "spielzeug", "prospekt", "brochure", "handbuch", "manuale", "anleitung", "werkstatthandbuch",
    "poster", "schlusselanhanger", "portachiav", "shirt", "maglietta", "abzieher", "estrattor", "werkzeug",
    "attrezz", "suche", "cerco", "reparatursatz",
    "rep-satz", "nachbau", "replica", "imitation", "abdeckung", "cover", "kappe", "staub", "faltenbalg",
    "soffietto",
]
# annunci di chi CERCA il pezzo: scartati sempre, anche nelle ricerche per codice.
# (difettosi e "für Bastler" non si scartano più: diventano lo stato "da revisionare")
ESCLUSIONI_SEMPRE = ["suche", "cerco", "compro", "kaufe"]

# pezzi che di solito si comprano e si vendono in coppia (destro + sinistro)
UNITA_COPPIA = {"carburatore", "cilindro", "testata", "collettore di scarico", "ammortizzatore"}

LATI = {
    "destro": ["destro", "destra", "destri", "destre", "dx", "rechts", "rechter", "rechte", "rechtes", "re", "right"],
    "sinistro": ["sinistro", "sinistra", "sinistri", "sinistre", "sx", "links", "linker", "linke", "linkes", "li", "left"],
    "anteriore": ["anteriore", "anteriori", "ant", "vorne", "vorn", "vorder", "vorderer", "vordere", "vorderes", "front"],
    "posteriore": ["posteriore", "posteriori", "post", "hinten", "hinterer", "hintere", "hinteres", "heck", "rear"],
}
_FORME_LATO = {}
for _lato, _forme in LATI.items():
    for _f in _forme:
        _FORME_LATO[_f] = _lato
OPPOSTI = {"destro": "sinistro", "sinistro": "destro", "anteriore": "posteriore", "posteriore": "anteriore"}

# parole italiane da ignorare nella descrizione
PAROLE_VUOTE = {
    "bmw", "boxer", "per", "di", "da", "del", "della", "dei", "delle", "con", "e", "il", "lo", "la", "i",
    "gli", "le", "un", "uno", "una", "originale", "originali", "orig", "usato", "usata", "usati", "nuovo",
    "nuova", "nuovi", "nos", "moto", "motocicletta", "ricambio", "ricambi", "pezzo", "pz", "a", "in", "x",
    "tipo", "mod", "modello", "2v", "valvole", "anni", "epoca", "d", "al", "alla",
}


def plurale_it(p: str) -> str:
    if len(p) <= 3:
        return p
    if p.endswith(("co", "go")):
        return p[:-1] + "hi"
    if p.endswith("io"):
        return p[:-1]
    if p.endswith("o"):
        return p[:-1] + "i"
    if p.endswith(("ca", "ga")):
        return p[:-1] + "he"
    if p.endswith("a"):
        return p[:-1] + "e"
    if p.endswith("e"):
        return p[:-1] + "i"
    return p


def _regex_forme(forme) -> Pattern:
    alt = "|".join(sorted((re.escape(f).replace(r"\ ", r"[\s\-]+") for f in forme), key=len, reverse=True))
    # finali ammessi per plurali tedeschi (Ventil-e, Feder-n, Ring-e ...)
    return re.compile(r"(?<![a-z0-9])(?:" + alt + r")(?:n|e|en|er|s|es)?(?![a-z0-9])")


@dataclass
class Voce:
    italiano: List[str]
    tedesco: List[str]
    classe: str
    escludi: List[str] = field(default_factory=list)
    regex: Optional[Pattern] = None
    query_tedesca: str = ""  # con gli umlaut, così come si scrive (Ölwanne)
    query_italiana: str = ""
    unita: str = "pezzo"  # unità di vendita abituale: pezzo / coppia / set

    @property
    def nome(self) -> str:
        return self.italiano[0]

    def query_it(self) -> str:
        return self.query_italiana or self.italiano[0]

    def query_de(self) -> str:
        return (self.query_tedesca or self.tedesco[0]).capitalize()

    def termini(self) -> List[str]:
        return self.italiano + self.tedesco

    def compila(self) -> "Voce":
        self.regex = _regex_forme(self.termini())
        return self


def _crea_voce(it: str, de: str, classe: str, escl: str, unita: str = "") -> Voce:
    forme_it = []
    for f in it.split("|"):
        f = normalizza(f)
        if not f:
            continue
        forme_it.append(f)
        prima, _, resto = f.partition(" ")
        pl = plurale_it(prima) + ((" " + resto) if resto else "")
        if pl != f:
            forme_it.append(pl)
    forme_de, originali_de = [], []
    for f in de.split("|"):
        f = f.strip()
        if not f:
            continue
        originali_de.append(f)
        base = normalizza(f)
        for v in [base] + sorted(varianti_umlaut(f) - {base}):
            if v not in forme_de:
                forme_de.append(v)
    escl_l = [normalizza(e) for e in escl.split("|") if e.strip()]
    classe = (classe or "M").strip().upper()[:1]
    if classe not in "PMGX":
        classe = "M"
    voce = Voce(forme_it, forme_de, classe, escl_l)
    voce.query_tedesca = originali_de[0] if originali_de else ""
    voce.query_italiana = normalizza(it.split("|")[0])
    if unita in ("pezzo", "coppia", "set"):
        voce.unita = unita
    elif voce.italiano and voce.italiano[0] in UNITA_COPPIA:
        voce.unita = "coppia"
    return voce.compila()


class Dizionario:
    def __init__(self, voci_extra: Optional[List[Voce]] = None):
        self.voci: List[Voce] = list(voci_extra or []) + [_crea_voce(*v) for v in _VOCI]
        # tutte le forme italiane, dalla più lunga alla più corta (prima "albero a camme" poi "albero")
        self._forme: List[Tuple[str, Voce]] = []
        for v in self.voci:
            for f in v.italiano + v.tedesco:
                self._forme.append((f, v))
        self._forme.sort(key=lambda fv: len(fv[0]), reverse=True)

    def __len__(self):
        return len(self.voci)

    def cerca(self, descrizione: str) -> Tuple[Optional[Voce], str]:
        """Trova la voce nella descrizione. Restituisce (voce, testo_restante)."""
        d = " " + normalizza(descrizione) + " "
        # In italiano il pezzo è la prima parola: "paraolio albero motore" è un paraolio,
        # "guarnizione testata" è una guarnizione. Vince la corrispondenza che inizia prima;
        # a parità, la più lunga ("albero a camme" batte "albero").
        migliore = None
        for forma, voce in self._forme:
            m = re.search(r"(?<![a-z0-9])" + re.escape(forma) + r"(?![a-z0-9])", d)
            if m and (migliore is None or (m.start(), -len(forma)) < (migliore[0].start(), -len(migliore[1]))):
                migliore = (m, forma, voce)
        if migliore:
            m, _, voce = migliore
            resto = (d[: m.start()] + " " + d[m.end():]).strip()
            return voce, re.sub(r"\s+", " ", resto)
        return None, normalizza(descrizione)


def lati_in(testo: str) -> List[str]:
    """Lati citati nel testo (destro, sinistro, anteriore, posteriore)."""
    trovati = []
    for p in re.findall(r"[a-z]+", normalizza(testo)):
        lato = _FORME_LATO.get(p)
        if lato and lato not in trovati:
            trovati.append(lato)
    return trovati


def carica_extra(percorso: str) -> Tuple[List[Voce], List[str]]:
    """Legge dizionario_extra.csv (italiano;tedesco;classe;escludi;unita). Restituisce (voci, avvisi)."""
    voci, avvisi = [], []
    if not percorso or not os.path.exists(percorso):
        return voci, avvisi
    for codifica in ("utf-8-sig", "cp1252"):
        try:
            with open(percorso, encoding=codifica, newline="") as fh:
                righe = list(csv.reader(fh, delimiter=";"))
            break
        except UnicodeDecodeError:
            continue
    else:
        return voci, ["dizionario_extra.csv: codifica non riconosciuta, file ignorato"]
    for n, r in enumerate(righe, 1):
        if not r or not r[0].strip() or r[0].strip().startswith("#"):
            continue
        if n == 1 and normalizza(r[0]) == "italiano":
            continue
        if len(r) < 2 or not r[1].strip():
            avvisi.append("dizionario_extra.csv riga {}: manca la traduzione tedesca".format(n))
            continue
        r = r + ["", "", ""]
        unita = normalizza(r[4])
        if unita and unita not in ("pezzo", "coppia", "set"):
            avvisi.append("dizionario_extra.csv riga {}: unità '{}' non valida (pezzo/coppia/set)".format(n, r[4]))
            unita = ""
        voci.append(_crea_voce(r[0], r[1], r[2] or "M", r[3], unita))
    return voci, avvisi
