import csv
import json
import os
import random
import re
import time
import unicodedata

from datetime       import date, datetime, timedelta
from pathlib        import Path
from urllib.error   import HTTPError, URLError
from urllib.request import Request

from urllib.parse   import urlencode
from urllib.request import urlopen

from ..exception import ChallengeBlocked
from .user_agent import get_user_agent

try:
    from zoneinfo import ZoneInfo
    PARIS = ZoneInfo("Europe/Paris")
except Exception:  # pragma: no cover
    PARIS = None

EXTRA_PARAMS = {"specialisation": "INTERNET"}
_DIAG_SHOWN = set()
_SANITY_SHOWN = False

COURSE_COLUMNS = [
    "course_id", "date", "reunion", "course", "hippodrome", "pays", "prix",
    "discipline", "specialite", "distance_m", "montant_prix", "heure_depart",
    "nb_partants_declares", "corde", "type_piste", "categorie", "statut_course",
    "arrivee", "conditions",
]

# mêmes noms/ordre que les CSV précédents, puis colonnes supplémentaires
HORSE_COLUMNS = [
    "numero", "cheval", "proprietaire", "entraineur", "num_corde", "sexe_robe",
    "age", "poids_kg", "jockey", "poids_monte_kg", "pere", "mere",
    "gains_euros", "derniere_course", "musique", "valeur",
    "statut", "position", "est_gagnant", "est_place", "temps_obtenu",
    "reduction_km", "race", "robe", "sexe", "oeilleres", "deferre", "eleveur",
    "pere_mere", "nb_courses", "nb_victoires", "nb_places", "nb_places_2e",
    "nb_places_3e", "gains_victoires_euros", "gains_place_euros",
    "gains_annee_euros", "gains_annee_prec_euros", "cote_direct",
    "cote_reference", "indicateur_tendance", "favori", "incident",
    "handicap_distance", "supplement", "engagement", "jument_pleine",
    "avis_entraineur", "allure",
]
CSV_COLUMNS = COURSE_COLUMNS + HORSE_COLUMNS


# --------------------------------------------------------------------------
# Utilitaires
# --------------------------------------------------------------------------
def log(msg):
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


def slugify(text, max_len=60):
    text = unicodedata.normalize("NFKD", str(text or ""))
    text = text.encode("ascii", "ignore").decode("ascii").lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return (text[:max_len].strip("-")) or "course"


def g(d, *keys, default=None):
    """Accès sûr dans des dictionnaires imbriqués."""
    cur = d
    for k in keys:
        if not isinstance(cur, dict) or k not in cur:
            return default
        cur = cur[k]
    return cur if cur is not None else default


def first(d, *names, default=None):
    """Première clé présente parmi plusieurs noms possibles."""
    for n in names:
        v = d.get(n) if isinstance(d, dict) else None
        if v is not None:
            return v
    return default


def num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def div(v, k):
    v = num(v)
    return round(v / k, 2) if v is not None else ""


def flatten(x):
    if isinstance(x, (list, tuple)):
        out = []
        for i in x:
            out.extend(flatten(i))
        return out
    return [x]


def write_atomic(path: Path, writer, encoding="utf-8", newline=None):
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding=encoding, newline=newline) as f:
        writer(f)
    os.replace(tmp, path)


class Throttle:
    def __init__(self, base_delay):
        self.base = max(0.0, base_delay)
        self.interval = self.base
        self.last = 0.0
        self.streak = 0

    def wait(self):
        jitter = random.uniform(0, 0.1 * self.interval) if self.interval else 0
        delta = self.interval + jitter - (time.monotonic() - self.last)
        if delta > 0:
            time.sleep(delta)
        self.last = time.monotonic()

    def success(self):
        self.streak += 1
        if self.streak >= 30 and self.interval > self.base:
            self.interval = max(self.base, self.interval / 1.5)
            self.streak = 0

    def slow_down(self):
        self.interval = min(max(self.interval, 1.0) * 2, 30.0)
        self.streak = 0
        log(f"  ralentissement : délai entre requêtes = {self.interval:.1f}s")


RATE_HEADERS = {"retry-after", "x-ratelimit-limit", "x-ratelimit-remaining",
                "x-ratelimit-reset", "ratelimit-limit", "ratelimit-remaining",
                "ratelimit-reset", "server", "cf-ray", "x-vercel-id"}


def server_wait(headers):
    if not headers:
        return None
    value = headers.get("Retry-After")
    if value:
        try:
            return max(0.0, float(value))
        except ValueError:
            pass
    for name in ("X-RateLimit-Reset", "RateLimit-Reset"):
        value = headers.get(name)
        if value:
            try:
                value = float(value)
                return max(0.0, value - time.time()) if value > 1e9 else max(0.0, value)
            except ValueError:
                pass
    return None


def fetch_json(url, throttle, timeout, max_retries, max_wait):
    """GET JSON. Retourne None si la ressource n'existe pas (400/404/204).
    Lève RuntimeError après échecs répétés, ChallengeBlocked si anti-bot."""
    if (not get_user_agent()) :
        raise Exception("The User Agent has not been defined")
    last_err = None
    for attempt in range(max_retries + 1):
        throttle.wait()
        wait = min(5 * 2 ** attempt, max_wait)
        try:
            req = Request(url, headers={"User-Agent": get_user_agent(),
                                        "Accept": "application/json",
                                        "Accept-Language": "fr-FR,fr;q=0.9"})
            with urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8")
            throttle.success()
            if not raw.strip():
                return None
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                low = raw[:600].lower()
                if "challenge" in low or "<html" in low:
                    raise ChallengeBlocked(raw[:300])
                raise
        except HTTPError as e:
            last_err = f"HTTP {e.code}"
            try:
                body = e.read().decode("utf-8", "replace")[:300]
            except Exception:
                body = ""
            if e.code not in _DIAG_SHOWN:
                _DIAG_SHOWN.add(e.code)
                hdrs = {k: v for k, v in (e.headers or {}).items()
                        if k.lower() in RATE_HEADERS}
                log(f"  [diagnostic] HTTP {e.code} sur {url}\n"
                    f"               en-têtes utiles : {hdrs}\n"
                    f"               corps : {body!r}")
            if e.code in (403, 429, 503) and any(
                    w in body.lower() for w in ("challenge", "captcha", "just a moment")):
                raise ChallengeBlocked(body) from e
            if e.code in (400, 404):
                throttle.success()
                return None
            if e.code in (408, 425, 429, 500, 502, 503, 504):
                if e.code == 429:
                    wait = min(20 * 2 ** attempt, max_wait)
                asked = server_wait(e.headers)
                if asked is not None:
                    wait = min(max(asked, 1.0) + 1, max_wait)
                throttle.slow_down()
            else:
                raise RuntimeError(f"HTTP {e.code} pour {url}") from e
        except (URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as e:
            last_err = repr(e)
        if attempt < max_retries:
            log(f"  {last_err} - nouvelle tentative dans {wait:.0f}s "
                f"({attempt + 1}/{max_retries})")
            time.sleep(wait)
    raise RuntimeError(f"échec après {max_retries + 1} tentatives ({last_err})")


def programme_url(day, base_url, suffix=""):
    return (f"{base_url}/programme/{day.strftime('%d%m%Y')}{suffix}?"
            + urlencode(EXTRA_PARAMS))


# --------------------------------------------------------------------------
# Transformation
# --------------------------------------------------------------------------
SEXE_CODES = {"MALES": "M", "MALE": "M", "FEMELLES": "F", "FEMELLE": "F",
              "HONGRES": "H", "HONGRE": "H"}


def heure_depart(v):
    if isinstance(v, (int, float)) and v > 1e9:
        ts = v / 1000 if v > 1e11 else v
        dt = datetime.fromtimestamp(ts, PARIS) if PARIS else datetime.fromtimestamp(ts)
        return dt.strftime("%H:%M:%S")
    return v or ""


def course_record(day, reunion, course):
    rnum, cnum = reunion.get("numOfficiel"), course.get("numOrdre")
    hippo = reunion.get("hippodrome") or {}
    arrivee = [x for x in flatten(course.get("ordreArrivee") or []) if x is not None]
    return {
        "course_id": f"{day.isoformat()}_R{rnum}C{cnum}",
        "date": day.isoformat(),
        "reunion": rnum,
        "course": cnum,
        "hippodrome": first(hippo, "libelleCourt", "libelleLong", default=""),
        "pays": g(reunion, "pays", "code", default=""),
        "prix": course.get("libelle") or course.get("libelleCourt") or "",
        "discipline": course.get("discipline") or "",
        "specialite": course.get("specialite") or "",
        "distance_m": course.get("distance"),
        "montant_prix": course.get("montantPrix"),
        "heure_depart": heure_depart(course.get("heureDepart")),
        "nb_partants_declares": course.get("nombreDeclaresPartants"),
        "corde": course.get("corde") or "",
        "type_piste": course.get("typePiste") or "",
        "categorie": course.get("categorieParticularite") or course.get("categorieStatut") or "",
        "statut_course": course.get("statut") or "",
        "arrivee": "|".join(str(x) for x in arrivee),
        "conditions": course.get("conditions") or "",
    }


def participant_record(p, day):
    global _SANITY_SHOWN
    gains = p.get("gainsParticipant") or {}
    rob = p.get("robe") or {}
    robe = first(rob, "libelleCourt", "libelleLong", default="") if isinstance(rob, dict) else str(rob)
    sexe_raw = str(p.get("sexe") or "")
    sexe = SEXE_CODES.get(sexe_raw.upper(), sexe_raw[:1].upper())
    pos = num(p.get("ordreArrivee"))
    hp, pcm = num(p.get("handicapPoids")), num(p.get("poidsConditionMonte"))
    poids = hp if hp else pcm
    direct = p.get("dernierRapportDirect") or {}
    ref = p.get("dernierRapportReference") or {}
    if not _SANITY_SHOWN and gains:
        _SANITY_SHOWN = True
        log("  [contrôle unités] gainsCarriere brut = "
            f"{gains.get('gainsCarriere')} -> converti en euros (÷100) = "
            f"{div(gains.get('gainsCarriere'), 100)} ; poids brut = {poids} "
            f"-> kg (÷10) = {div(poids, 10)}. Vérifiez que cela semble cohérent.")
    return {
        "numero": p.get("numPmu"),
        "cheval": p.get("nom"),
        "proprietaire": p.get("proprietaire") or "",
        "entraineur": p.get("entraineur") or "",
        "num_corde": p.get("placeCorde") or "",
        "sexe_robe": f"{sexe}.{robe}" if robe else sexe,
        "age": p.get("age"),
        "poids_kg": div(poids, 10),
        "jockey": first(p, "driver", "jockey", default=""),
        "poids_monte_kg": div(pcm, 10) if pcm and hp and pcm != hp else "",
        "pere": p.get("nomPere") or "",
        "mere": p.get("nomMere") or "",
        "gains_euros": div(gains.get("gainsCarriere"), 100),
        "derniere_course": "",  # non fourni par cet endpoint
        "musique": p.get("musique") or "",
        "valeur": p.get("handicapValeur") if p.get("handicapValeur") is not None else "",
        "statut": p.get("statut") or "",
        "position": pos if pos is not None else "",
        "est_gagnant": (pos == 1) if pos is not None else "",
        "est_place": (pos in (1, 2, 3)) if pos is not None else "",
        "temps_obtenu": p.get("tempsObtenu") if p.get("tempsObtenu") is not None else "",
        "reduction_km": p.get("reductionKilometrique") if p.get("reductionKilometrique") is not None else "",
        "race": p.get("race") or "",
        "robe": robe,
        "sexe": sexe_raw,
        "oeilleres": p.get("oeilleres") or "",
        "deferre": p.get("deferre") or "",
        "eleveur": p.get("eleveur") or "",
        "pere_mere": p.get("nomPereMere") or "",
        "nb_courses": p.get("nombreCourses"),
        "nb_victoires": p.get("nombreVictoires"),
        "nb_places": p.get("nombrePlaces"),
        "nb_places_2e": p.get("nombrePlacesSecond"),
        "nb_places_3e": p.get("nombrePlacesTroisieme"),
        "gains_victoires_euros": div(gains.get("gainsVictoires"), 100),
        "gains_place_euros": div(gains.get("gainsPlace"), 100),
        "gains_annee_euros": div(gains.get("gainsAnneeEnCours"), 100),
        "gains_annee_prec_euros": div(gains.get("gainsAnneePrecedente"), 100),
        "cote_direct": direct.get("rapport") if direct.get("rapport") is not None else "",
        "cote_reference": ref.get("rapport") if ref.get("rapport") is not None else "",
        "indicateur_tendance": first(direct, "nombreIndicateurTendance", default=""),
        "favori": direct.get("favoris") if direct.get("favoris") is not None else "",
        "incident": p.get("incident") or "",
        "handicap_distance": p.get("handicapDistance") if p.get("handicapDistance") is not None else "",
        "supplement": p.get("supplement") if p.get("supplement") is not None else "",
        "engagement": p.get("engagement") if p.get("engagement") is not None else "",
        "jument_pleine": p.get("jumentPleine") if p.get("jumentPleine") is not None else "",
        "avis_entraineur": p.get("avisEntraineur") or "",
        "allure": p.get("allure") or "",
    }


def save_course(day, reunion, course, participants_json, year_dir):
    rec = course_record(day, reunion, course)
    folder = year_dir / "_".join([
        day.isoformat(), f"R{rec['reunion']}C{rec['course']}",
        slugify(rec["hippodrome"], 25), slugify(rec["prix"], 50)])
    folder.mkdir(parents=True, exist_ok=True)

    plist = []
    if isinstance(participants_json, dict):
        plist = participants_json.get("participants") or []
    elif isinstance(participants_json, list):
        plist = participants_json
    rows = [participant_record(p, day) for p in plist if isinstance(p, dict)]
    rows.sort(key=lambda r: (r["position"] == "", r["position"] or 0,
                             num(r["numero"]) or 0))

    def write_csv(f):
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS, extrasaction="ignore")
        w.writeheader()
        for r in (rows or [{}]):
            w.writerow({**rec, **r})

    json_name = slugify(rec["prix"], 80) + ".json"
    doc = {"course": {**rec, "arrivee": flatten(course.get("ordreArrivee") or [])},
           "chevaux": rows,
           "brut": {"course": course, "participants": plist}}
    write_atomic(folder / json_name,
                 lambda f: json.dump(doc, f, ensure_ascii=False, indent=2))
    # course.csv écrit en dernier : sa présence = course complète (reprise)
    write_atomic(folder / "course.csv", write_csv, encoding="utf-8-sig", newline="")
    return len(rows)


def course_folder_done(day, reunion, course, year_dir):
    rec = course_record(day, reunion, course)
    folder = year_dir / "_".join([
        day.isoformat(), f"R{rec['reunion']}C{rec['course']}",
        slugify(rec["hippodrome"], 25), slugify(rec["prix"], 50)])
    return (folder / "course.csv").exists()


def process_day(day, out_dir, throttle, timeout, max_retries, max_wait,
                france_only, disciplines, overwrite, base_url):
    """Retourne (nb_courses, nb_chevaux) ou None si pas de programme."""
    data = fetch_json(programme_url(day, base_url), throttle, timeout, max_retries, max_wait)
    reunions = g(data or {}, "programme", "reunions", default=None)
    if not reunions:
        return None
    year_dir = out_dir / str(day.year)
    nb_c = nb_h = 0
    for reunion in reunions:
        pays = g(reunion, "pays", "code", default="")
        if france_only and pays and pays.upper() not in ("FRA", "FR"):
            continue
        for course in reunion.get("courses") or []:
            disc = str(course.get("discipline") or "").upper()
            if disciplines and disc not in {d.upper() for d in disciplines}:
                continue
            if not overwrite and course_folder_done(day, reunion, course, year_dir):
                continue
            url = programme_url(
                day, base_url, f"/R{reunion.get('numOfficiel')}/C{course.get('numOrdre')}/participants")
            pj = fetch_json(url, throttle, timeout, max_retries, max_wait)
            nb_h += save_course(day, reunion, course, pj, year_dir)
            nb_c += 1
    return nb_c, nb_h