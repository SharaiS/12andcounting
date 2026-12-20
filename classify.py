"""Label rules for Amsterdam street names. Import: normalise_gender, normalise_category, classify_street, apply_labels."""
import re
import pandas as pd

GENDERS = ("male", "female", "unknown")
# 'Work' = a play, novel, poem, song or painting. 'Dynasties and couples' = a family, royal house or married couple.
CATEGORIES = ("human", "Plant", "Place", "Object", "Animal", "Work", "Dynasties and couples", "other")

# Street types that add_space() separates from the name, so "Rozenstraat" becomes "Rozen straat"
STREET_TYPES_PATTERN = re.compile(r'(?<!\s)(straat|brug|singel|burg|hof|plein|gracht|laan|weg|boulevard|steeg|gouw|post|pad|park|baan|plantsoen|toren|berg|veld|dreef|dorp|dijk|kade)\b', re.IGNORECASE)

# A street-type suffix says what kind of road it is, not what it is named after.
SUFFIX = (r"(dwarsstraat|dwars straat|straat|brug|singel|burgwal|hofje|hof|plein|gracht|laantje|laan|weg|boulevard|steeg|gouw|pad|"
          r"parkweg|baan|plantsoen|dreef|dijk|kade|sluis|tunnel|allee|passage|gang|markt|werf|steiger|station)$")
PREFIX = r"^(eerste|tweede|derde|vierde|vijfde|zesde|1e|2e|3e|korte|lange|nieuwe|oude|grote|kleine|brede|wijde|enge|binnen|buiten|metrostation)\s+"

# Whole-word starts, checked on the core name only. First match wins.
KEYWORDS = {
    "Animal": r"meeuw|merel|nachtegaal|reiger|zwaluw|lijster|leeuwerik|specht|spreeuw|vink|mees\b|mezen|kieviet|kievit|koekoek|grutto|karekiet|karakiet|"
              r"havik|valk|buizerd|sperwer|adelaar|arend|ekster|duif|duiven|zwaan|zwanen|ganzen|fazant|pauw|pelikaan|flamingo|kolibri|kanarie|ooievaar|pluvier|"
              r"beer\b|beren|wolven|herten|zebra|kameel|kamelen|konijn|hazen|egel\b|salamander|dolfijn|walvis|karper|snoek|baars|bullen?\b|vogel|rotgans|kalveren|kattenrug|nijlpaard",
    "Plant": r"roos\b|rozen|tulp|anjer|anjelier|goudsbloem|goudbloem|lelie|linde|eik\b|eiken|kastanje|wilg|populier|ceder|boom|bomen|bloem|bloesem|plant(?!age|soen|ijn)|"
             r"gras\b|hei\b|heide|palm|dahlia|chrysant|gladiool|gladiolen|hyacint|iris|jasmijn|hortensia|hoortensia|lupine|magnolia|malus|lathyrus|violen|viool|aster|azalea|"
             r"begonia|brem|distel|iep\b|iepen|elzen|elsen|els\b|esdoorn|essen|berk|beuk|abelen|abeel|dennen|sparren|spar\b|lariks|hazelaar|lijsterbes|meidoorn|notenboom|"
             r"ribes|brandnetel|gouden regen|mubretia|nemesia|annemonen|anemonen|bieten|veeneik|druiven|vergeet mij niet|kweek",
    "Place": r"amstel|amsterdam|noord|oost|zuid|west|polder|eiland|muider|diemer|gein\b|gaasper|flevo|bijlmer|banne|meer\b|park|parijs|benelux|bethlem|hollandse",
    "Object": r"molen|toren|klok|poort|schans|haven|huis\b|kerk|sloot|dam\b|sluis|klooster|brouwer[iy]|laarzen|knuppel",
}

def core(name):
    """The meaningful part of a street name, lower case: 'Monnikendammer plantsoen' -> 'monnikendammer'."""
    s = str(name).strip().lower()
    s = re.sub(PREFIX, "", s)
    t = re.sub(r"\s*" + SUFFIX, "", s).strip(" -")
    return t or s

def classify_street(name):
    c = core(name)
    for category, pattern in KEYWORDS.items():
        if re.search(r"\b(?:" + pattern + ")", c):
            return category
    return "other"

def normalise_gender(value):
    v = "" if pd.isna(value) else str(value).strip().lower()
    return v if v in ("male", "female") else "unknown"          # funknown, known, ' unknown', Place, ''

def normalise_category(value):
    v = "" if pd.isna(value) else str(value).strip().lower()
    v = {"othern": "other"}.get(v, v)
    return {c.lower(): c for c in CATEGORIES}.get(v, "other")

def apply_labels(labels, corrections):
    """labels: road_name, gender, classification. Normalise, apply the corrections file, enforce human <=> male/female."""
    out = labels.copy()
    out["gender"] = out["gender"].map(normalise_gender)
    out["classification"] = out["classification"].map(normalise_category)
    fix = corrections.set_index("road_name")
    hit = out["road_name"].isin(fix.index)
    out.loc[hit, "gender"] = out.loc[hit, "road_name"].map(fix["new_gender"])
    out.loc[hit, "classification"] = out.loc[hit, "road_name"].map(fix["new_classification"])
    gendered = out["gender"].isin(["male", "female"])
    out.loc[gendered, "classification"] = "human"
    if "new_road_name" in fix:
        rename = fix["new_road_name"].dropna()
        out["road_name"] = out["road_name"].replace(rename.to_dict())
    return out

# road_name is the key that joins every file, so it keeps its spelling. Use display_name() only for labels and tables.
PARTICLES = r"(van|von|de|den|der|het|'t|en|in|op|aan|ter|ten|te|'s)"

def display_name(name):
    """Readable spelling: "DaniëL De Langestraat" -> "Daniël de Langestraat". PostgreSQL's INITCAP caused the odd capitals."""
    s = str(name).strip()
    s = re.sub(r"(?<=[^\W\d_])(?<=[^\x00-\x7f])[^\W\d_]", lambda m: m.group().lower(), s)   # DaniëL -> Daniël
    s = re.sub(r"(?<=\w)(['’])S\b", r"\1s", s)                                              # King'S -> King's
    s = re.sub(r"(^|[\s-])'([ST])\b", lambda m: m.group(1) + "'" + m.group(2).lower(), s)    # 'S-Graveland -> 's-Graveland
    s = re.sub(r"\bIj", "IJ", s)
    return re.sub(r"(?<=[\s-])" + PARTICLES + r"(?=[\s-])", lambda m: m.group().lower(), s, flags=re.I)  # not at the start

def api_name(name):
    """What to send to the gender API: the full name without prefix or street type ('Eerste Jan Steen straat' -> 'Jan Steen')."""
    s = re.sub(PREFIX, "", str(name).strip(), flags=re.I)
    return re.sub(r"\s*" + SUFFIX, "", s, flags=re.I).strip(" -") or s
