import json
import os
import re
import time
import hashlib
import random
import subprocess
from datetime import datetime
import feedparser
import requests
from bs4 import BeautifulSoup
import schedule

# ==============================================================================
# CONFIGURARE LAORAFIXA.RO + OLLAMA LOCAL (GEMMA 3 12B + DUBLA CORECTURA DOOM3)
# ==============================================================================
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434/api/chat")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "gemma3:12b")

PEXELS_API_KEY = os.getenv("PEXELS_API_KEY", "")
UNSPLASH_ACCESS_KEY = os.getenv("UNSPLASH_ACCESS_KEY", "")

# Fluxuri RSS oficiale din România
RSS_FEEDS = [
    ("Agerpres", "https://www.agerpres.ro/rss"),
    ("Digi24", "https://www.digi24.ro/rss"),
    ("HotNews", "https://hotnews.ro/feed"),
    ("Euronews România", "https://www.euronews.ro/rss"),
    ("G4Media", "https://www.g4media.ro/feed")
]

DIRECTOR_PROIECT = os.path.dirname(os.path.abspath(__file__))
DB_FILE = os.path.join(DIRECTOR_PROIECT, "stiri.json")
HISTORY_FILE = os.path.join(DIRECTOR_PROIECT, "istoric_linkuri.json")

CATEGORII_VALIDE = [
    "Actualitate",
    "Europa",
    "Economie",
    "Tech & Știință",
    "Cultură",
    "Verde"
]

CATEGORII_CAUTARE_RO = {
    "Actualitate": "știri actualitate oraș presă",
    "Europa": "uniunea europeană bruxelles arhitectură",
    "Economie": "economie finanțe afaceri bursă",
    "Tech & Știință": "tehnologie știință laborator calculatoare",
    "Cultură": "cultură muzeu teatru artă",
    "Verde": "energie regenerabilă natură mediu sustenabilitate"
}

FALLBACK_IMAGES = {
    "Actualitate": [
        "https://images.unsplash.com/photo-1504711434969-e33886168f5c?auto=format&fit=crop&w=1200&q=80",
        "https://images.unsplash.com/photo-1495020689067-958852a7765e?auto=format&fit=crop&w=1200&q=80"
    ],
    "Europa": [
        "https://images.unsplash.com/photo-1519677100203-a0e668c92439?auto=format&fit=crop&w=1200&q=80",
        "https://images.unsplash.com/photo-1467269204594-9661b134dd2b?auto=format&fit=crop&w=1200&q=80"
    ],
    "Economie": [
        "https://images.unsplash.com/photo-1611974789855-9c2a0a7236a3?auto=format&fit=crop&w=1200&q=80",
        "https://images.unsplash.com/photo-1526304640581-d334cdbbf45e?auto=format&fit=crop&w=1200&q=80"
    ],
    "Tech & Știință": [
        "https://images.unsplash.com/photo-1518770660439-4636190af475?auto=format&fit=crop&w=1200&q=80",
        "https://images.unsplash.com/photo-1451187580459-43490279c0fa?auto=format&fit=crop&w=1200&q=80"
    ],
    "Cultură": [
        "https://images.unsplash.com/photo-1514525253161-7a46d19cd819?auto=format&fit=crop&w=1200&q=80",
        "https://images.unsplash.com/photo-1507676184212-d03ab07a01bf?auto=format&fit=crop&w=1200&q=80"
    ],
    "Verde": [
        "https://images.unsplash.com/photo-1473341304170-971dccb5ac1e?auto=format&fit=crop&w=1200&q=80",
        "https://images.unsplash.com/photo-1466611653911-95081537e5b7?auto=format&fit=crop&w=1200&q=80"
    ]
}


# ==============================================================================
# UTILITARE FIȘIERE & EXTRAGERE TEXT
# ==============================================================================
def incarca_json(cale, implicit):
    if os.path.exists(cale):
        try:
            with open(cale, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return implicit
    return implicit


def salveaza_json(cale, date):
    with open(cale, "w", encoding="utf-8") as f:
        json.dump(date, f, ensure_ascii=False, indent=2)


def extrage_text_articol(url):
    try:
        antete = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }
        raspuns = requests.get(url, headers=antete, timeout=12)
        raspuns.encoding = raspuns.apparent_encoding
        supa = BeautifulSoup(raspuns.text, "html.parser")

        for eticheta in supa(["script", "style", "nav", "footer", "header", "aside"]):
            eticheta.decompose()

        paragrafe = [
            p.get_text(" ", strip=True)
            for p in supa.find_all("p")
            if len(p.get_text(strip=True)) > 65
        ]
        return "\n".join(paragrafe[:10])
    except Exception as e:
        print(f"   [!] Eroare la extragerea textului ({url}): {e}")
        return ""


# ==============================================================================
# SELECȚIE FOTOGRAFII GRATUITE (CĂUTARE ÎN LIMBA ROMÂNĂ)
# ==============================================================================
def cauta_foto_pexels(cautare_ro, imagini_folosite):
    if not PEXELS_API_KEY:
        return None
    try:
        raspuns = requests.get(
            "https://api.pexels.com/v1/search",
            headers={"Authorization": PEXELS_API_KEY},
            params={
                "query": cautare_ro,
                "locale": "ro-RO",
                "orientation": "landscape",
                "size": "large",
                "per_page": 8
            },
            timeout=8
        )
        if raspuns.status_code == 200:
            for foto in raspuns.json().get("photos", []):
                url_img = foto["src"].get("large2x") or foto["src"].get("large")
                if url_img and url_img not in imagini_folosite:
                    return {
                        "url": url_img,
                        "credit": f"Foto: {foto.get('photographer', 'Autor')} / Pexels"
                    }
    except Exception as e:
        print(f"   [!] Eroare API Pexels: {e}")
    return None


def cauta_foto_unsplash(cautare_ro, imagini_folosite):
    if not UNSPLASH_ACCESS_KEY:
        return None
    try:
        raspuns = requests.get(
            "https://api.unsplash.com/search/photos",
            headers={"Authorization": f"Client-ID {UNSPLASH_ACCESS_KEY}"},
            params={
                "query": cautare_ro,
                "lang": "ro",
                "orientation": "landscape",
                "per_page": 8
            },
            timeout=8
        )
        if raspuns.status_code == 200:
            for element in raspuns.json().get("results", []):
                url_img = element["urls"].get("regular")
                if url_img and url_img not in imagini_folosite:
                    fotograf = element.get("user", {}).get("name", "Autor")
                    return {
                        "url": url_img,
                        "credit": f"Foto: {fotograf} / Unsplash"
                    }
    except Exception as e:
        print(f"   [!] Eroare API Unsplash: {e}")
    return None


def selecteaza_imagine_articol(cuvinte_cheie_ro, categorie, imagini_folosite):
    interogari = [q for q in [cuvinte_cheie_ro, CATEGORII_CAUTARE_RO.get(categorie, "știri actualitate")] if q]
    for q in interogari:
        rezultat = cauta_foto_pexels(q, imagini_folosite)
        if rezultat:
            return rezultat
        rezultat = cauta_foto_unsplash(q, imagini_folosite)
        if rezultat:
            return rezultat

    lista_rezerva = FALLBACK_IMAGES.get(categorie, FALLBACK_IMAGES["Actualitate"])
    disponibile = [u for u in lista_rezerva if u not in imagini_folosite] or lista_rezerva
    return {
        "url": random.choice(disponibile),
        "credit": "Foto: Arhivă LaOraFixă / Unsplash"
    }


# ==============================================================================
# RESCRIERE JURNALISTICĂ ÎN 2 PAȘI (REDACTOR + CORECTOR DOOM3)
# ==============================================================================
def curata_si_parseaza_json(text_brut):
    curat = re.sub(r"^```(?:json)?\s*|\s*```$", "", text_brut.strip(), flags=re.IGNORECASE)
    return json.loads(curat)


def este_text_in_romana(text):
    cuvinte_ro = {" și ", " în ", " de ", " la ", " cu ", " pentru ", " din ", " care ", " sunt ", " fost "}
    text_mic = f" {text.lower()} "
    are_diacritice = any(c in text_mic for c in "ăâîșț")
    potriviri = sum(1 for cuv in cuvinte_ro if cuv in text_mic)
    return are_diacritice or potriviri >= 3


def corecteaza_gramatical_ollama(date_articol):
    mesaj_sistem = (
        "Ești corector profesionist de limba română (conform DOOM3) la publicația LaOraFixă.ro. "
        "Primești un articol în format JSON și corectezi STRICT greșelile gramaticale, dezacordurile "
        "(gen, număr, caz — ex: 'doi bărbați' -> 'a doi bărbați'), exprimările traduse forțat din engleză "
        "și majusculele inutile din titlu. Păstrezi sensul și structura JSON exactă."
    )

    mesaj_utilizator = f"""
Corectează gramatical și stilistic următorul articol în limba română:

REGULI DE CORECTURĂ:
1. Verifică toate acordurile dintre subiect și predicat, respectiv substantiv și adjectiv (ex: 'creșteri nominale', NU 'creșteri nominală').
2. Verifică folosirea corectă a cazului genitiv-dativ cu 'a', 'al', 'ai', 'ale' (ex: 'fuga a doi bărbați', NU 'fuga doi bărbați').
3. În câmpul "title", folosește majusculă DOAR la primul cuvânt și la numele proprii (orașe, instituții, persoane). Nu scrie fiecare cuvânt cu literă mare!
4. Elimină orice cuvânt din altă limbă sau formulare nefirească în română.
5. Folosește diacriticele românești corecte (ă, â, î, ș, ț).

JSON DE CORECTAT:
{json.dumps(date_articol, ensure_ascii=False, indent=2)}
"""

    date_cerere = {
        "model": OLLAMA_MODEL,
        "messages": [
            {"role": "system", "content": mesaj_sistem},
            {"role": "user", "content": mesaj_utilizator}
        ],
        "format": "json",
        "stream": False,
        "options": {
            "temperature": 0.15,
            "num_ctx": 3072
        }
    }

    raspuns = requests.post(OLLAMA_URL, json=date_cerere, timeout=180)
    if raspuns.status_code != 200:
        raise RuntimeError(f"Ollama Corector ({raspuns.status_code}): {raspuns.text}")
    return curata_si_parseaza_json(raspuns.json()["message"]["content"])


def rescrie_cu_ollama(titlu_original, text_brut, sursa):
    mesaj_sistem = (
        "Ești jurnalist senior la portalul românesc de știri 'LaOraFixă.ro'. "
        "Scrii EXCLUSIV în limba română literară, naturală și corectă gramatical, cu diacritice (ă, â, î, ș, ț). "
        "Răspunzi DOAR printr-un obiect JSON valid."
    )

    mesaj_utilizator = f"""
Rescrie știrea de mai jos într-un stil jurnalistic profesionist, clar și natural în limba română.

REGULI OBLIGATORII:
1. Gândește și scrie direct în limba română firească (nu traduce structuri din engleză).
2. Folosește majusculă în titlu DOAR la începutul titlului și la substantivele proprii.
3. Evită formulările greoaie; preferă propoziții clare, cu acorduri gramaticale impecabile.
4. NU copia fraze din textul sursă. Reformulează integral ideile.
5. În ultimul paragraf, menționează discret sursa informației (ex: "potrivit datelor publicate de {sursa}" sau "informează {sursa}").
6. Alege UNA dintre categoriile exacte: Actualitate, Europa, Economie, Tech & Știință, Cultură, Verde.
7. În "cuvinteCheieFoto" scrie 2-3 cuvinte simple în română pentru căutarea fotografiei.

Returnează STRICT acest JSON:
{{
  "title": "Titlul articolului în română",
  "summary": "Rezumat scurt de 1-2 fraze în română",
  "category": "Una din categoriile valide",
  "readTime": "3 min",
  "cuvinteCheieFoto": "cuvinte cheie foto",
  "content": [
    "Paragraful 1...",
    "Paragraful 2...",
    "Paragraful 3 (cu menționarea sursei {sursa})..."
  ]
}}

TITLU ORIGINAL: {titlu_original}
TEXT BRUT:
{text_brut[:2800]}
"""

    date_cerere = {
        "model": OLLAMA_MODEL,
        "messages": [
            {"role": "system", "content": mesaj_sistem},
            {"role": "user", "content": mesaj_utilizator}
        ],
        "format": "json",
        "stream": False,
        "options": {
            "temperature": 0.25,
            "num_ctx": 3072
        }
    }

    raspuns = requests.post(OLLAMA_URL, json=date_cerere, timeout=180)
    if raspuns.status_code != 200:
        raise RuntimeError(f"Ollama Redactor ({raspuns.status_code}): {raspuns.text}")
    date_brute = curata_si_parseaza_json(raspuns.json()["message"]["content"])

    # PASUL 2: Corectură gramaticală dedicată (DOOM3)
    date = corecteaza_gramatical_ollama(date_brute)

    categorie = date.get("category", "Actualitate")
    if categorie not in CATEGORII_VALIDE:
        categorie = "Actualitate"

    lista_paragrafe = date.get("content", [])
    if isinstance(lista_paragrafe, str):
        lista_paragrafe = [p.strip() for p in lista_paragrafe.split("\n") if p.strip()]

    titlu_nou = date.get("title", "").strip()
    text_complet = f"{titlu_nou} {' '.join(lista_paragrafe)}"

    if not titlu_nou or len(lista_paragrafe) < 2:
        raise ValueError("Răspuns JSON incomplet generat de Ollama.")

    if not este_text_in_romana(text_complet):
        raise ValueError("Textul generat nu este în limba română. Se respinge articolul.")

    return {
        "title": titlu_nou,
        "summary": date.get("summary", lista_paragrafe[0]).strip(),
        "category": categorie,
        "readTime": date.get("readTime", "3 min").strip(),
        "cuvinteCheieFoto": date.get("cuvinteCheieFoto", "").strip(),
        "content": lista_paragrafe
    }


# ==============================================================================
# PUBLICARE AUTOMATĂ PE GITHUB PAGES
# ==============================================================================
def publica_pe_github():
    try:
        subprocess.run(["git", "add", "stiri.json"], cwd=DIRECTOR_PROIECT, check=True)
        rezultat = subprocess.run(
            ["git", "commit", "-m", f"Actualizare stiri {datetime.now().strftime('%Y-%m-%d %H:%M')}"],
            cwd=DIRECTOR_PROIECT,
            capture_output=True,
            text=True
        )
        if "nothing to commit" not in rezultat.stdout:
            subprocess.run(["git", "push"], cwd=DIRECTOR_PROIECT, check=True)
            print("[OK] Știrile noi au fost publicate live pe GitHub Pages!")
    except Exception as e:
        print(f"[!] Eroare la trimiterea pe GitHub: {e}")


# ==============================================================================
# FLUX PRINCIPAL (RULARE AUTOMATĂ DIN ORĂ ÎN ORĂ)
# ==============================================================================
def verifica_ollama():
    try:
        r = requests.get(OLLAMA_URL.replace("/api/chat", "/api/tags"), timeout=5)
        if r.status_code == 200:
            modele = [m["name"] for m in r.json().get("models", [])]
            print(f"[OK] Ollama este activ. Modele disponibile: {', '.join(modele)}")
            return True
    except Exception as e:
        print(f"[EROARE] Nu mă pot conecta la Ollama ({OLLAMA_URL}): {e}")
    return False


def proceseaza_stiri():
    ora_curenta = datetime.now().strftime("%Y-%m-%d %H:%M")
    print(f"\n[{ora_curenta}] Pornire ciclu redacțional LaOraFixă.ro (Model: {OLLAMA_MODEL})...")

    if not verifica_ollama():
        print("Se sare peste acest ciclu până când serverul Ollama este pornit.")
        return

    istoric = incarca_json(HISTORY_FILE, [])
    stiri_curente = incarca_json(DB_FILE, [])
    imagini_folosite = {s.get("image") for s in stiri_curente[:30] if s.get("image")}
    articole_noi = 0

    candidati = []
    for sursa_nume, feed_url in RSS_FEEDS:
        try:
            flux = feedparser.parse(feed_url)
            for intrare in flux.entries[:2]:
                hash_link = hashlib.md5(intrare.link.encode("utf-8")).hexdigest()
                if hash_link not in istoric:
                    candidati.append((intrare, sursa_nume, hash_link))
        except Exception as e:
            print(f"   [!] Eroare flux RSS {sursa_nume}: {e}")

    # Procesăm top 5 știri noi
    for intrare, sursa_nume, hash_link in candidati[:5]:
        print(f" -> Procesare: {intrare.title[:75]}... ({sursa_nume})")
        text_brut = extrage_text_articol(intrare.link) or BeautifulSoup(intrare.get("summary", ""), "html.parser").get_text()

        if len(text_brut) < 150:
            print("    [Omis] Text prea scurt pentru rescriere jurnalistică.")
            istoric.append(hash_link)
            continue

        try:
            articol_ai = rescrie_cu_ollama(intrare.title, text_brut, sursa_nume)
            categorie = articol_ai["category"]
            cuvinte_foto = articol_ai["cuvinteCheieFoto"]

            foto_info = selecteaza_imagine_articol(cuvinte_foto, categorie, imagini_folosite)
            imagini_folosite.add(foto_info["url"])

            este_principal = (articole_noi == 0)
            articol_final = {
                "id": int(time.time() * 1000) + articole_noi,
                "category": categorie,
                "title": articol_ai["title"],
                "summary": articol_ai["summary"],
                "author": "Redacția LaOraFixă",
                "time": datetime.now().strftime("Astăzi, %H:%M"),
                "readTime": articol_ai["readTime"],
                "featured": este_principal,
                "breaking": este_principal,
                "image": foto_info["url"],
                "imageCredit": foto_info["credit"],
                "content": articol_ai["content"]
            }

            if este_principal:
                for s in stiri_curente:
                    s["featured"] = False
                    s["breaking"] = False

            stiri_curente.insert(0, articol_final)
            istoric.append(hash_link)
            articole_noi += 1
            print(f"    [+] Publicat: {articol_final['title']} [{categorie}] | Foto: '{cuvinte_foto}' -> {foto_info['credit']}")

        except Exception as e:
            print(f"    [!] Eroare la rescrierea cu Ollama: {e}")

    salveaza_json(DB_FILE, stiri_curente[:60])
    salveaza_json(HISTORY_FILE, istoric[-600:])
    print(f"[{datetime.now().strftime('%H:%M')}] Ciclu încheiat. {articole_noi} articole noi adăugate în {DB_FILE}.")

    if articole_noi > 0:
        publica_pe_github()


if __name__ == "__main__":
    proceseaza_stiri()
    schedule.every().hour.at(":00").do(proceseaza_stiri)

    print("\nPlanificator activ: LaOraFixă.ro va actualiza știrile în limba română la fiecare oră fixă (:00).")
    while True:
        schedule.run_pending()
        time.sleep(20)