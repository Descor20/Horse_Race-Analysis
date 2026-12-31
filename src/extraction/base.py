from pathlib import Path
from datetime import date

from .utils import *
from ..loading import LoadingBar

def load(out: Path|str, start: date, end: date, disciplines: list[str] = None, delay: float = 1.0, timeout: float = 30.0,
        max_retries: int = 3, max_wait: int = 900, max_failed_days: int = 2,
        france_only: bool = True, overwrite: bool = True, client_id: int = 0):
    """
    Main pipeline of the extraction script.  

    :param out: The output folder.
    :param start: The date of the beginning date for the extraction.
    :param end: The date of the ending date for the extraction.
    :param discipline: TODO
    :param delay: The waiting time between 2 api call.
    :param timeout: The time during which the script wait for the API answer before considering a fail.
    :param max_retries: The number of max retry after a fail fetch.
    :param max_wait: The maximum waiting time in milli-seconds of TODO
    :param max_failed_days: TODO
    :param france_only: A boolean that represent if the searching scope only include France.
    :param overwrite: A boolean that specify if the data should be rewritten or not.
    """
    if start > end:
        raise ValueError("The start date should be lower than the end date")

    if (type(out) == str) :
        out = Path(out)
    
    out.mkdir(parents=True, exist_ok=True)
    done_file = out / ".done_dates.txt"
    failed_file = out / ".failed_dates.txt"
    empty_file = out / ".days_without_data.tsv"

    base_url = f"https://online.turfinfo.api.pmu.fr/rest/client/{client_id}"

    done = set()
    if done_file.exists() and not overwrite:
        done = {l.strip() for l in done_file.read_text().splitlines() if l.strip()}

    todo = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    todo = [d for d in todo if d.isoformat() not in done]
    log(f"{len(todo)} jours à traiter ({start} -> {end}). "
        f"Compter env. 1 requête/jour + 1 par course, soit ~{len(todo) * 30 * delay / 3600:.1f} h "
        "en moyenne si ~30 courses/jour.")

    throttle = Throttle(delay)
    stats = {"jours": 0, "vides": 0, "echecs": 0, "courses": 0, "chevaux": 0}
    consecutive_failures = 0
    current_year, year_races = None, 0

    loading = LoadingBar(len(todo))
    try:
        for day in todo:
            if day.year != current_year:
                if current_year is not None:
                    log(f"== {current_year} terminé : {year_races} courses ==")
                current_year, year_races = day.year, 0
            try:
                result = process_day(day, out, throttle, timeout, max_retries,
                                     max_wait, france_only, disciplines, overwrite, base_url=base_url)
            except RuntimeError as e:
                log(f"{day} : ÉCHEC ({e}) - sera réessayé à la prochaine exécution")
                stats["echecs"] += 1
                with open(failed_file, "a") as f:
                    f.write(day.isoformat() + "\n")
                consecutive_failures += 1
                if consecutive_failures >= max_failed_days:
                    log("ARRÊT : le serveur refuse les requêtes "
                        f"({consecutive_failures} jours d'affilée en échec). Voir la "
                        "ligne [diagnostic] ci-dessus. Relancez plus tard, augmentez "
                        "DELAY ou changez de réseau.")
                    break
                loading.next()
                continue
            consecutive_failures = 0

            if result is None:
                stats["vides"] += 1
                with open(empty_file, "a", encoding="utf-8") as f:
                    f.write(f"{day.isoformat()}\tpas de programme\n")
            else:
                nb_c, nb_h = result
                stats["courses"] += nb_c
                stats["chevaux"] += nb_h
                year_races += nb_c
                if stats["jours"] % 10 == 0:
                    log(f"{day} : {nb_c} courses, {nb_h} chevaux")
            stats["jours"] += 1
            with open(done_file, "a") as f:
                f.write(day.isoformat() + "\n")
            loading.next()
    except ChallengeBlocked:
        log("ARRÊT : l'API répond par un challenge anti-bot. Ce n'est pas une limite "
            "de débit et le script ne cherche pas à contourner cette protection. "
            "Essayez depuis votre ordinateur / un autre réseau, ou choisissez une "
            "autre source de données.")
    except KeyboardInterrupt:
        log("Interruption : ré-exécutez la cellule pour reprendre.")

    log(f"Terminé : {stats['jours']} jours traités, {stats['courses']} courses, "
        f"{stats['chevaux']} chevaux, {stats['vides']} jours sans programme, "
        f"{stats['echecs']} échecs.")
    return stats